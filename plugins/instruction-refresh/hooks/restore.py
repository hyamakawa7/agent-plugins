import fcntl
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import uuid
from typing import NamedTuple


LIMIT = 9000
INTRO = (
    "会話が compact されたため、プロジェクト指示の全文を入れ直します。"
    "プロジェクト指示は要約の言い換えではなく、以下の全文に従ってください。"
    "会話で決まったことと依頼されたことは、要約のとおり続けてください。\n\n"
)
CONTINUATION = "プロジェクト指示の続きです。\n\n"


CHUNK_CHARS = LIMIT
CHUNK_LINES = 180
PROJECT_INSTRUCTIONS = re.compile(
    r'<project-instructions nonce="([0-9a-fA-F]+)"(?:\s[^>]*)?>(.*?)</project-instructions nonce="\1">',
    re.S,
)
SESSION_CONTEXT = re.compile(r'<session-context nonce="([0-9a-fA-F]+)">')
INSTRUCTIONS_START = re.compile(r'^<project-instructions nonce="[0-9a-fA-F]+"', re.M)
SKILL_BASE = re.compile(r"^Base directory for this skill: (.+)$", re.M)
SKILL_FRONTMATTER = re.compile(r"\A---[^\S\n]*\n.*?^---[^\S\n]*(?:\n|\Z)", re.M | re.S)
SKILL_PLACEHOLDER = re.compile(r"\$ARGUMENTS(?:\[\d+\])?|\$\d+|\$\{[A-Za-z_][A-Za-z_0-9]*\}")
SKILL_TRUNCATION = "[... skill content truncated for compaction"
STALE_IN_CONTEXT = ""
COMPACT_EXEMPT_TOOLS = {"Skill", "ToolSearch"}


class Transcript(NamedTuple):
    before: dict
    after: dict
    attached: set
    files: dict
    skills: dict


class SyncedFile(NamedTuple):
    account: Path
    plugin: str
    relative: Path


def projects_session():
    return os.environ.get("CLAUDE_CODE_PROJECTS_SESSION") == "1"


def fields(value):
    return value if isinstance(value, dict) else {}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_path(event):
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id or Path(session_id).name != session_id:
        return None
    root = os.environ.get("INSTRUCTION_REFRESH_STATE_DIR")
    directory = Path(root) if root is not None else Path(tempfile.gettempdir()) / "instruction-refresh"
    return directory / f"{session_id}.json"


def edit_state(event, change):
    path = state_path(event)
    if path is None:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+", encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            snapshot = file.read()
            state = json.loads(snapshot) if snapshot else {"files": {}, "before": {}, "after": {}, "skill_bases": []}
            before = json.dumps(state, sort_keys=True)
            result = change(state)
            if not snapshot or json.dumps(state, sort_keys=True) != before:
                file.seek(0)
                json.dump(state, file)
                file.truncate()
            return result
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


def transcript_entries(event, markers):
    path = event.get("transcript_path")
    if not isinstance(path, str) or not path:
        raise FileNotFoundError
    with open(path, encoding="utf-8") as transcript:
        for line in transcript:
            if markers and not any(marker in line for marker in markers):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def text_blocks(content):
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for block in content:
            if fields(block).get("type") == "text" and isinstance(block.get("text"), str):
                yield block["text"]


def extract_instructions(text):
    wrapper = SESSION_CONTEXT.match(text)
    if wrapper:
        end = text.find(f'</session-context nonce="{wrapper[1]}">', wrapper.end())
        start = INSTRUCTIONS_START.search(text, wrapper.end(), end)
        if start is None:
            return None
        text = text[start.start():end]
    match = PROJECT_INSTRUCTIONS.match(text)
    return match[2].strip() if match else None


def save_instructions(event):
    prompt = event.get("prompt")
    text = extract_instructions(prompt) if isinstance(prompt, str) else None
    if text is not None:
        edit_state(event, lambda state: state.update(instructions=text))


def first_instructions(event):
    try:
        for row in transcript_entries(event, ('"user"',)):
            if row.get("type") == "user":
                content = fields(row.get("message")).get("content")
                for text in text_blocks(content):
                    instructions = extract_instructions(text)
                    if instructions is not None:
                        return instructions
                return None
    except (OSError, UnicodeError):
        return None
    return None


def registered_source(event):
    path = state_path(event)
    if path is None:
        return None, None
    try:
        data = json.loads(path.with_suffix(".sources.json").read_text(encoding="utf-8"))
        source = Path(fields(fields(data).get("instructions")).get("path"))
        if source.is_absolute():
            text = source.read_bytes().decode("utf-8")
            if text:
                return text, str(source)
    except (OSError, ValueError, TypeError):
        pass
    return None, None


def begin_compact(event, state, text, source):
    bases = {Path(base) for base in state["skill_bases"]}
    bases.update(transcript_skill_bases(event))
    roots = bases | {Path.home().joinpath(".claude", "plugins").resolve()}
    files = {markdown_identity(Path(key)): key for key in state["files"]}
    for path in transcript_reads(event, roots):
        files[markdown_identity(path)] = str(path)
    source_path = real_path(source) if source else None
    source_identity = markdown_identity(source_path) if source_path is not None else None
    files.pop(source_identity, None)
    state["files"] = dict.fromkeys(files.values())
    skills = {base / "SKILL.md" for base in bases if markdown_identity(base / "SKILL.md") not in files}
    transcript = scan_transcript(event)
    if transcript is not None:
        skills.update(transcript.skills)
    state["skill_md"] = dict.fromkeys(str(path) for path in sorted(skills) if markdown_identity(path) != source_identity)
    state.pop("sending", None)
    state.pop("markdown_cursor", None)
    state.pop("source_cursor", None)
    state.pop("live_skills", None)
    state["before"].update(state["after"])
    state["after"].clear()
    state.pop("skill_reads", None)
    state.pop("skill_notice", None)
    if text is None:
        text = state.get("instructions")
    revisions = SOURCE_REVISION.findall(text or "")
    if revisions:
        state["source_revision"] = revisions[-1]
    state["compact"] = {
        "epoch": uuid.uuid4().hex,
        "instructions": {"path": source, "sha256": digest(text or "")},
    }
    publish(state)
    return text


def publish(state):
    record = state.get("compact")
    if record is None:
        return
    paths, manifests = {}, {}
    for ledger in (state["files"], state.get("skill_md", {})):
        for key, value in ledger.items():
            path = Path(key)
            current = current_markdown(markdown_identity(path), path, manifests)
            paths[str(current)] = value
    record["pending"] = sorted(path for path, value in paths.items() if value is None or value is True)
    record["delivered"] = {}
    for path, value in paths.items():
        if not isinstance(value, str):
            continue
        current = None
        if value:
            try:
                current = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            except OSError:
                pass
        record["delivered"][path] = value if value == current else None


def units(text):
    return len(text.encode("utf-16-le")) // 2


def instruction_parts(text):
    size = units(text)
    first_budget = LIMIT - units(INTRO)
    if size <= first_budget:
        return [INTRO + text]

    second_budget = LIMIT - units(CONTINUATION)
    if size > first_budget + second_budget:
        return []

    length = 0
    offset = 0
    for line in text.splitlines(keepends=True):
        length += units(line)
        if length > first_budget:
            break
        offset += len(line)
        if size - length <= second_budget:
            return [INTRO + text[:offset], CONTINUATION + text[offset:]]
    return []


def restore_instructions(event, part):
    if event.get("source") != "compact":
        return None

    text, source = registered_source(event)
    if text is None:
        text = first_instructions(event)
    if part == 1:
        restored = edit_state(event, lambda state: begin_compact(event, state, text, source))
        if text is None:
            text = restored
    elif text is None:
        text = edit_state(event, lambda state: state.get("instructions"))
    if not isinstance(text, str) or not text:
        return None

    parts = instruction_parts(text)
    if not parts and part == 1:
        path = state_path(event)
        if path is None:
            return None
        destination = path.with_name(f"{path.stem}-instructions.md")
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as file:
            file.write(text)
        parts = [f"プロジェクト指示を書いたファイル {destination} を Read で読み直してから続けてください。"]
    if part <= len(parts):
        return {"hookEventName": "SessionStart", "additionalContext": parts[part - 1]}
    return None


def tool_uses(row):
    content = fields(row.get("message")).get("content")
    for block in content if isinstance(content, list) else []:
        if fields(block).get("type") == "tool_use":
            yield block


def scan_transcript(event):
    before, after, attached, files, skills = {}, {}, set(), {}, {}
    compacted = False
    try:
        markers = ('"compact_boundary"', '"Skill"', '"attachment"')
        for row in transcript_entries(event, markers):
            row_type = row.get("type")
            if row_type == "system" and row.get("subtype") == "compact_boundary":
                before.update(after)
                after.clear()
                attached.clear()
                files.clear()
                skills.clear()
                compacted = True
            elif row_type == "assistant":
                for call in tool_uses(row):
                    name = fields(call.get("input")).get("skill")
                    if call.get("name") == "Skill" and isinstance(name, str) and name:
                        after[name] = None
            elif row_type == "attachment" and compacted:
                attachment = fields(row.get("attachment"))
                kind = attachment.get("type")
                cwd = row.get("cwd") or event.get("cwd")
                if kind == "invoked_skills" and isinstance(attachment.get("skills"), list):
                    for skill in attachment["skills"]:
                        name = fields(skill).get("name")
                        if isinstance(name, str):
                            attached.add(name)
                        content = fields(skill).get("content")
                        if isinstance(content, str):
                            first_line, _, body = content.partition("\n")
                            for base in skill_bases(first_line, cwd):
                                skills[base / "SKILL.md"] = body
                elif kind == "file" and isinstance(attachment.get("filename"), str):
                    path = real_path(attachment["filename"], cwd)
                    if path is not None:
                        file = fields(fields(attachment.get("content")).get("file"))
                        count, total = file.get("numLines"), file.get("totalLines")
                        content = file.get("content")
                        if (file.get("startLine") == 1 and isinstance(total, int) and count == total
                                and not file.get("truncatedByTokenCap") and isinstance(content, str)):
                            files.setdefault(markdown_identity(path), set()).add(content)
    except (OSError, UnicodeDecodeError):
        return None
    return Transcript(before, after, attached, files, skills)


def short_name(name):
    return name.rsplit(":", 1)[-1]


def missing_skills(before, restored):
    restored_short_names = {short_name(name) for name in restored}
    missing = []
    for name in before:
        short = short_name(name)
        if name in restored or short in restored:
            continue
        if ":" not in name and name in restored_short_names:
            continue
        missing.append(name)
    qualified_short_names = {short_name(name) for name in missing if ":" in name}
    return [name for name in missing if name not in qualified_short_names]


def check_skills_reinvoked(event, transcript, state, reading):
    if event["tool_name"] in COMPACT_EXEMPT_TOOLS:
        return None
    if transcript is not None:
        missing = missing_skills(transcript.before, transcript.attached | transcript.after.keys())
    else:
        missing = missing_skills(state["before"], state["after"]) if state is not None else []
    if not missing:
        return None

    bases, manifests, paths = {}, {}, {}
    if transcript is not None:
        transcript_skill_bases(event, bases)
    bases.update((state or {}).get("skill_paths", {}))
    for name in missing:
        base = bases.get(name)
        if base is None:
            candidates = {base for recorded, base in bases.items() if not missing_skills([name], {recorded})}
            if len(candidates) == 1:
                base = candidates.pop()
        if base is not None:
            path = Path(base) / "SKILL.md"
            current = real_path(current_markdown(markdown_identity(path), path, manifests))
            if current is not None:
                paths[name] = current

    reads = {Path(path) for path in (state or {}).get("skill_reads", [])}
    if paths and transcript is not None:
        reads.update(transcript_reads(event, {path.parent for path in paths.values()}, after_boundary=True))
    missing = [name for name in missing if paths.get(name) not in reads]
    if not missing:
        return None
    if reading is not None and any(paths.get(name) == reading for name in missing):
        return None

    names = "、".join(missing)
    known = "、".join(str(paths[name]) for name in missing if name in paths)
    read_hint = f"（{known}）" if known else ""
    return tuple(sorted(missing)), (
        f"会話が compact された後、前に呼んだ skill「{names}」が付け直されていません。"
        "Skill ツールで呼び直すか、"
        f"対応する SKILL.md{read_hint} を Read で全文読んで、本文を読み込み直してください。"
    )


def real_path(path, cwd=None):
    try:
        return (Path(cwd or Path.cwd()) / Path(path).expanduser()).resolve()
    except (OSError, RuntimeError, ValueError):
        return None


@lru_cache(maxsize=1)
def synced_root():
    return real_path(Path.home() / ".claude/plugins/synced")


def markdown_identity(path):
    root = synced_root()
    if root is not None and path.is_relative_to(root):
        parts = path.relative_to(root).parts
        if len(parts) >= 3:
            account, folder, *relative = parts
            plugin = re.sub(r"~g(?:[2-9]|[1-9][0-9]+)$", "", folder)
            return SyncedFile(root / account, plugin, Path(*relative))
    return path


def manifest_plugins(account):
    try:
        manifest = fields(json.loads((account / "manifest.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    plugins = manifest.get("plugins")
    if not isinstance(plugins, list):
        return {}
    return {
        entry["name"]: entry
        for entry in plugins if isinstance(fields(entry).get("name"), str)
    }


def current_markdown(identity, recorded, manifests):
    if not isinstance(identity, SyncedFile):
        return recorded
    account, plugin, relative = identity
    if account not in manifests:
        manifests[account] = manifest_plugins(account)
    folder = manifest_folder(account, plugin, manifests[account])
    if folder is None:
        return recorded
    try:
        return folder / relative if folder.is_dir() else recorded
    except OSError:
        return recorded


def manifest_folder(account, plugin, plugins):
    if plugin not in plugins:
        return None
    generation = plugins[plugin].get("generation", 1)
    if type(generation) is not int or generation < 1:
        return None
    return account / (plugin if generation == 1 else f"{plugin}~g{generation}")


def skill_bases(content, cwd):
    for text in text_blocks(content):
        for base in SKILL_BASE.findall(text):
            path = real_path(base.strip(), cwd)
            if path is not None:
                yield path


def transcript_skill_bases(event, named=None):
    calls, bases = {}, set()
    try:
        for row in transcript_entries(event, ('"Skill"', 'Base directory for this skill')):
            content = fields(row.get("message")).get("content")
            cwd = row.get("cwd") or event.get("cwd")
            if row.get("type") == "assistant":
                for call in tool_uses(row):
                    if call.get("name") == "Skill" and call.get("id"):
                        calls[call["id"]] = fields(call.get("input")).get("skill")
            elif row.get("type") == "user":
                if row.get("isMeta") is True:
                    bases.update(skill_bases(content, cwd))
                for block in content if isinstance(content, list) else []:
                    if (fields(block).get("type") == "tool_result" and not block.get("is_error")
                            and block.get("tool_use_id") in calls):
                        name = calls[block["tool_use_id"]]
                        for base in skill_bases(block.get("content"), cwd):
                            if named is not None and isinstance(name, str):
                                named[name] = str(base)
                            bases.add(base)
    except (OSError, UnicodeError):
        pass
    return bases


def record_skill(event, args, response):
    requested = args.get("skill")
    if not isinstance(requested, str) or not requested:
        return
    name = fields(response).get("commandName")
    if not isinstance(name, str) or not name or (":" not in name and ":" in requested):
        name = requested
    content = response.get("content", response.get("text")) if isinstance(response, dict) else response

    def change(state):
        state["after"][name] = None
        bases = set(state["skill_bases"])
        for text in text_blocks(content):
            first_line, _, body = text.partition("\n")
            for base in skill_bases(first_line, event.get("cwd")):
                bases.add(str(base))
                state.setdefault("skill_paths", {})[name] = str(base)
                mark_delivered(state, base / "SKILL.md", skill_body=body)
        state["skill_bases"] = sorted(bases)

    edit_state(event, change)


def markdown_path(path, roots):
    return (
        path is not None and path.suffix == ".md"
        and any(path != root and path.is_relative_to(root) for root in roots)
    )


def whole_read(args, result, cwd):
    file = result.get("file") or {}
    if not isinstance(file, dict) or file.get("truncatedByTokenCap"):
        return None
    if "offset" in args or "limit" in args:
        return None
    start, count, total = file.get("startLine"), file.get("numLines"), file.get("totalLines")
    if isinstance(total, int) and (start != 1 or not isinstance(count, int) or count < total):
        return None
    path = (args.get("file_path") or file.get("filePath") or file.get("file_path")
            or result.get("file_path") or result.get("filePath"))
    return real_path(path, cwd) if isinstance(path, str) else None


def record_read(args, response, cwd, roots):
    path = whole_read(args, response, cwd)
    if markdown_path(path, roots) and (path.is_file() or isinstance(fields(response.get("file")).get("content"), str)):
        return [path]
    return []


def bash_output(response, command, cwd):
    if any(response.get(flag) for flag in (
            "persistedOutputPath", "persistedOutputSize", "stdoutTruncated", "outputTruncated",
            "isTruncated", "truncated", "truncatedByTokenCap", "interrupted")):
        return None, None
    stdout = response.get("stdout")
    if not isinstance(stdout, str):
        return None, None
    if "\n" in command.strip():
        return stdout, None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        return stdout, None
    if not words or words[0] not in ("cat", "/bin/cat", "/usr/bin/cat"):
        return stdout, None
    args = words[2:] if words[1:2] == ["--"] else words[1:]
    if len(args) == 1 and not args[0].startswith("-") and not any(c in args[0] for c in "$`*?["):
        return stdout, real_path(args[0], cwd)
    return stdout, None


def transcript_reads(event, roots, *, after_boundary=False, observed=None):
    calls, manifests = {}, {}
    recent = []
    compacted = not after_boundary
    try:
        for row in transcript_entries(event, ('"Read"', '"Bash"', '"tool_result"', '"compact_boundary"')):
            if (after_boundary or observed is not None) and row.get("type") == "system" and row.get("subtype") == "compact_boundary":
                if observed is not None:
                    observed.clear()
                recent.clear()
                calls.clear()
                compacted = True
            if not compacted:
                continue
            cwd = row.get("cwd") or event.get("cwd")
            if row.get("type") == "assistant":
                for call in tool_uses(row):
                    if call.get("name") in ("Read", "Bash") and call.get("id"):
                        calls[call["id"]] = call, cwd
            if row.get("type") != "user":
                continue
            content = fields(row.get("message")).get("content")
            result = fields(row.get("toolUseResult"))
            if result.get("is_error") or result.get("isError") or result.get("success") is False:
                continue
            for block in content if isinstance(content, list) else []:
                if fields(block).get("type") != "tool_result" or block.get("is_error"):
                    continue
                match = calls.pop(block.get("tool_use_id"), None)
                if match is None:
                    continue
                call, call_cwd = match
                args = fields(call.get("input"))
                if call["name"] == "Read":
                    if not isinstance(fields(result.get("file")).get("totalLines"), int):
                        continue
                    path = whole_read(args, result, call_cwd or cwd)
                else:
                    path = bash_output(result, args.get("command") or "", call_cwd or cwd)[1]
                if markdown_path(path, roots):
                    if observed is not None:
                        shown = (fields(result.get("file")).get("content", block.get("content"))
                                 if call["name"] == "Read" else result.get("stdout"))
                        if call["name"] == "Bash" and isinstance(shown, str):
                            shown = cat_content(path, shown)
                        if isinstance(shown, str):
                            observed[markdown_identity(path)] = (str(path), digest(shown))
                        continue
                    recent.append(path if after_boundary else current_markdown(markdown_identity(path), path, manifests))
    except (OSError, UnicodeError):
        pass
    return recent


def bash_paths(command, cwd, roots):
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        words = []
    for word in words:
        if word.endswith(".md"):
            path = real_path(word, cwd)
            if markdown_path(path, roots):
                yield path


def record_bash(args, response, cwd, roots):
    command = args.get("command", "")
    stdout, cat = bash_output(response, command, cwd)
    output = (stdout or "").rstrip("\n")
    if cat is not None and projects_session() and isinstance(markdown_identity(cat), SyncedFile):
        return [cat] if markdown_path(cat, roots) else []
    if len(output) < 200:
        return []
    if cat is not None:
        return [cat] if markdown_path(cat, roots) else []

    named = set(bash_paths(command, cwd, roots))
    candidates = named.copy()
    for root in roots:
        for directory, _, names in os.walk(root):
            for name in names:
                if name.endswith(".md"):
                    path = real_path(Path(directory) / name)
                    if markdown_path(path, roots):
                        candidates.add(path)
    surrounded = "\n" + output + "\n"
    groups = {}
    for path in sorted(candidates):
        try:
            content = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            continue
        text = content.rstrip("\n")
        if len(content) >= 200 and text and "\n" + text + "\n" in surrounded:
            groups.setdefault(text, []).append(path)
    return [
        path for group in groups.values() for path in group
        if len(group) == 1 or path in named or re.search(
            r"(?<![\w./-])" + re.escape(str(path)) + r"(?![\w./-])", command
        )
    ]


def cat_content(path, stdout):
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError):
        return stdout
    return raw if raw.rstrip("\n") == stdout.rstrip("\n") else stdout


def mark_delivered(state, path, *, shown=None, skill_body=None):
    key = str(path)
    identity = markdown_identity(path)
    value = STALE_IN_CONTEXT
    try:
        text = shown if isinstance(shown, str) else path.read_bytes().decode("utf-8")
        if skill_body is None:
            value = digest(text)
        else:
            rendered = SKILL_FRONTMATTER.sub("", text, count=1).strip().replace("${CLAUDE_SKILL_DIR}", str(path.parent))
            if skill_prefix_length(skill_body, rendered) == len(rendered):
                value = digest(text)
    except (OSError, UnicodeError):
        pass
    if skill_body is not None and value and projects_session() and isinstance(identity, SyncedFile):
        state.setdefault("live_skills", {})[key] = value
    if state.get("markdown_cursor", {}).get("path") == key:
        state.pop("markdown_cursor", None)
    for ledger in (state["files"], state.get("skill_md", {})):
        matching = [old for old in ledger if markdown_identity(Path(old)) == identity]
        if not matching and (ledger is not state["files"] or skill_body is not None):
            continue
        for old in matching:
            del ledger[old]
        ledger[key] = value
        if (state.get("sending") or {}).get("key") in matching:
            state.pop("sending", None)
    publish(state)


def record_tool(event):
    tool = event.get("tool_name")
    args, response = fields(event.get("tool_input")), event.get("tool_response")
    result = fields(response)
    if result.get("is_error") or result.get("isError") or result.get("success") is False:
        return
    if tool == "Skill":
        record_skill(event, args, response)
        return

    recorder = {"Read": record_read, "Bash": record_bash}.get(tool)
    if recorder is None:
        return

    def change(state):
        roots = {Path.home().joinpath(".claude", "plugins").resolve()}
        roots.update(Path(base) for base in state["skill_bases"])
        roots.update(transcript_skill_bases(event))
        cwd = event.get("cwd")
        stdout, cat = bash_output(result, args.get("command", ""), cwd) if tool == "Bash" else (None, None)
        if cat is not None and markdown_path(cat, roots) and projects_session():
            stdout = cat_content(cat, stdout)
        if "compact" in state:
            if tool == "Read":
                file = fields(result.get("file"))
                skill_read = whole_read(args, result, cwd) if isinstance(file.get("totalLines"), int) else None
            else:
                skill_read = cat
            if skill_read is not None and skill_read.name == "SKILL.md" and markdown_path(skill_read, roots):
                reads = state.setdefault("skill_reads", [])
                if str(skill_read) not in reads:
                    reads.append(str(skill_read))
                if tool == "Bash":
                    current = current_markdown(markdown_identity(skill_read), skill_read, {})
                    if real_path(current) == skill_read:
                        mark_delivered(state, skill_read, shown=stdout)
                    return
        paths = recorder(args, result, cwd, roots)
        if not paths:
            return
        if tool == "Read":
            path = paths[0]
            current = current_markdown(markdown_identity(path), path, {})
            synced_read = projects_session() and isinstance(markdown_identity(path), SyncedFile)
            if "compact" not in state or real_path(current) == path or synced_read:
                mark_delivered(state, path, shown=fields(result.get("file")).get("content"))
        else:
            for path in paths:
                mark_delivered(state, path, shown=stdout if path == cat else None)

    edit_state(event, change)


def chunks(text, budget):
    parts, part, length = [], [], 0
    for line in text.splitlines(keepends=True):
        size = units(line)
        while size > budget:
            lo, hi = 1, min(len(line), budget)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if units(line[:mid]) <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            if part:
                parts.append("".join(part))
                part, length = [], 0
            parts.append(line[:lo])
            line = line[lo:]
            size = units(line)
        if part and (length + size > budget or len(part) >= CHUNK_LINES):
            parts.append("".join(part))
            part, length = [], 0
        part.append(line)
        length += size
    if part:
        parts.append("".join(part))
    return parts or [""]


def header(path, index, total, skill, continuation):
    if skill:
        instructions = "付け直された本文の続きです。" if continuation else "付け直された本文の代わりに、これに従ってください。"
        return (
            f"hook が skill の現在の本文を差し込みます（{index}/{total}、{path}）。"
            f"{instructions}Base directory は {path.parent} です。\n\n"
        )
    return (
        f"hook が plugin の現在の Markdown を差し込みます（{index}/{total}、{path}）。"
        "前に読んだものの代わりに、これに従ってください。\n\n"
    )


def skill_prefix_length(attached, current):
    body, truncated, _ = attached.partition(SKILL_TRUNCATION)
    body = body.strip()
    parts = SKILL_PLACEHOLDER.split(current)
    first, last = parts[0], parts[-1]
    if truncated:
        if first.startswith(body):
            return len(body)
        if len(parts) == 1 or not body.startswith(first):
            return None
        remaining = body[len(first):]
        for token, literal in zip(SKILL_PLACEHOLDER.finditer(current), parts[1:]):
            if not literal:
                continue
            _, found, tail = remaining.partition(literal)
            if not found:
                for length in range(min(len(remaining), len(literal) - 1), 0, -1):
                    if remaining.endswith(literal[:length]):
                        return token.end() + length
                return None
            remaining = tail
            if not remaining:
                return token.end() + len(literal)
        return None

    without_args = re.sub(r"(?:^|\n)ARGUMENTS: [^\n]*\Z", "", body).rstrip()
    for shown in (body, without_args):
        if len(parts) == 1:
            if shown == current:
                return len(current)
        elif shown.startswith(first) and shown.endswith(last) and len(shown) >= len(first) + len(last):
            remaining = shown[len(first):len(shown) - len(last)]
            for literal in filter(None, parts[1:-1]):
                _, found, tail = remaining.partition(literal)
                if not found:
                    break
                remaining = tail
            else:
                return len(current)
    return None


def inject(state, transcript, reading):
    attached = transcript.files if transcript is not None else {}
    skills = {markdown_identity(path): (path, body) for path, body in transcript.skills.items()} if transcript else {}
    files, skill_md = state["files"], state.get("skill_md", {})
    recorded = {markdown_identity(Path(key)): (files, key) for key in files}
    compacted = "compact" in state
    if compacted:
        known = {markdown_identity(Path(key)) for key in skill_md}
        source = state["compact"]["instructions"]["path"]
        source_path = real_path(source) if source else None
        if source_path is not None:
            known.add(markdown_identity(source_path))
        for identity, (path, _) in skills.items():
            if identity not in known:
                skill_md[str(path)] = None
    recorded.update((markdown_identity(Path(key)), (skill_md, key)) for key in skill_md)
    sending = state.get("sending") or {}
    manifests = {}
    texts = []
    deferred_chunk = False
    for identity, (ledger, key) in recorded.items():
        value = ledger[key]
        if value is not None and not (value is True and compacted):
            continue
        skill = identity in skills
        if ledger is skill_md and not skill and identity not in attached:
            continue  # The Skill re-call request owns it.
        path = current_markdown(identity, Path(key), manifests)
        if reading is not None and real_path(path) == reading:
            deferred_chunk |= sending.get("key") == key
            continue
        try:
            content = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            continue
        version = digest(content)
        if content in attached.get(identity, ()):
            ledger[key] = version
            continue
        if ledger is skill_md and not skill:
            continue
        notice = None
        continuation = False
        if path.name == "SKILL.md":
            if skill:
                content = SKILL_FRONTMATTER.sub("", content, count=1).strip()
            content = content.replace("${CLAUDE_SKILL_DIR}", str(path.parent))
            if skill:
                prefix = skill_prefix_length(skills[identity][1], content)
                if prefix == len(content):
                    ledger[key] = version
                    continue
                if prefix is not None:
                    content = content[prefix:]
                    continuation = True
            if SKILL_PLACEHOLDER.search(content):
                notice = f"Skill ツールで {path} を呼び直して、本文の引数を展開してください。"
        # 見出しも上限に含める。分割数は本文の UTF-16 単位数を超えない。
        size = max(1, units(content))
        budget = CHUNK_CHARS - units(header(path, size, size, skill, continuation))
        if budget < 2:
            continue
        parts = [notice] if notice else chunks(content, budget)
        same = (sending.get("key") == key and sending.get("path", key) == str(path)
                and sending.get("version") == version)
        index = sending["next"] if same and sending["next"] < len(parts) else 0
        text = notice or header(path, index + 1, len(parts), skill, continuation) + parts[index]
        joined = "\n\n".join(texts + [text])
        if texts and (units(joined) > CHUNK_CHARS or joined.count("\n") >= CHUNK_LINES + 10):
            break
        texts.append(text)
        if index + 1 < len(parts):
            state["sending"] = {"key": key, "path": str(path), "version": version, "next": index + 1}
            return joined
        ledger[key] = (STALE_IN_CONTEXT if skill else False) if notice else version
    if not deferred_chunk:
        state.pop("sending", None)
    return "\n\n".join(texts)


SOURCE_REVISION = re.compile(r"^原文: ([^/\s@]+/[^/\s@]+@[0-9a-fA-F]{7,40})(?![0-9a-fA-F])", re.M)


def project_source(event):
    text, path = registered_source(event)
    if path:
        return text, path
    path = Path(os.environ.get("PROJECTS_CORE_DIR", "/mnt/project-files/projects-core")) / "current.md"
    try:
        return path.read_bytes().decode("utf-8"), str(path)
    except (OSError, UnicodeError):
        return None, None


def live_updates(event, state, reading):
    if not projects_session():
        return None
    files = state["files"]
    if not state.get("recovered_reads") and event.get("transcript_path") and Path(event["transcript_path"]).is_file():
        observed = {}
        transcript_reads(event, {synced_root()}, observed=observed)
        known = {markdown_identity(Path(key)) for key in files}
        for identity, (key, version) in observed.items():
            if identity not in known:
                files[key] = version
        state["recovered_reads"] = True

    source, source_path = project_source(event)
    revisions = SOURCE_REVISION.findall(source or "")
    if revisions:
        revision = revisions[-1]
        if "source_revision" not in state:
            previous = SOURCE_REVISION.findall(first_instructions(event) or state.get("instructions") or "")
            state["source_revision"] = previous[-1] if previous else revision
        if state["source_revision"] != revision or "source_cursor" in state:
            heading = "プロジェクト指示が更新されたので、hook が今の全文を差し込みます"
            return live_part(state, "source_cursor", source_path, revision, source, heading,
                             "以前のものの代わりにこれに従ってください。", state, "source_revision")

    manifests = {}
    tracked = {}
    for ledger in (state.get("skill_md", {}), state.get("live_skills", {}), files):
        tracked.update((markdown_identity(Path(key)), (ledger, key)) for key in ledger)
    for identity, (ledger, key) in tracked.items():
        seen = ledger[key]
        if not isinstance(identity, SyncedFile) or not isinstance(seen, str) or not seen:
            continue
        if identity.account not in manifests:
            manifests[identity.account] = manifest_plugins(identity.account)
        plugins = manifests[identity.account]
        folder = manifest_folder(identity.account, identity.plugin, plugins)
        if folder is None:
            continue
        path = folder / identity.relative
        if path == reading or real_path(path) != path or str(path) == source_path:
            continue
        try:
            body = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            continue
        version = digest(body)
        if seen == version and state.get("markdown_cursor", {}).get("path") != str(path):
            continue
        label = plugins[identity.plugin].get("version", "不明")
        heading = f"hook が plugin「{identity.plugin}」の現在のバージョン {label} の Markdown を差し込みます"
        detail = "前に読んだものの代わりに、これに従ってください。"
        if path.name == "SKILL.md":
            detail += f"この skill の Base directory は {path.parent} です。"
        return live_part(state, "markdown_cursor", str(path), version, body, heading, detail, ledger, key)
    return None


def live_part(state, cursor, path, version, body, heading, detail, ledger, key):
    def title(index, total):
        return f"{heading}（{index}/{total}、{path}）。{detail}\n\n"

    size = max(1, units(body))
    budget = min(7000, LIMIT - units(title(size, size)))
    if budget < 2:
        return None
    parts = chunks(body, budget)
    progress = state.get(cursor, {})
    index = progress.get("next", 0) if (progress.get("path"), progress.get("version")) == (path, version) else 0
    if index >= len(parts):
        index = 0
    if index + 1 < len(parts):
        state[cursor] = {"path": path, "version": version, "next": index + 1}
    else:
        state.pop(cursor, None)
        ledger[key] = version
        publish(state)
    return title(index + 1, len(parts)) + parts[index]


def pre_tool_use(event):
    transcript = scan_transcript(event)
    tool, args, cwd = event["tool_name"], fields(event.get("tool_input")), event.get("cwd")
    reading = None
    if tool == "Read":
        reading = whole_read(args, {}, cwd)
    elif tool == "Bash":
        _, cat = bash_output({"stdout": ""}, args.get("command", ""), cwd)
        if cat is not None and cat.name == "SKILL.md":
            reading = cat

    def change(state):
        missing = check_skills_reinvoked(event, transcript, state, reading)
        if missing is not None:
            key = list(missing[0])
            if state.get("skill_notice") == key:
                missing = None
            else:
                state["skill_notice"] = key
        files, skills = state["files"].copy(), state.get("skill_md", {}).copy()
        context = inject(state, transcript, reading)
        if files != state["files"] or skills != state.get("skill_md", {}):
            publish(state)
        return context or live_updates(event, state, reading), missing

    result = edit_state(event, change)
    context, missing = result or (None, None)
    if result is None:
        missing = check_skills_reinvoked(event, transcript, None, reading)
    texts = [text for text in (context, missing[1] if missing else None) if text]
    if not texts:
        return None
    return {"hookEventName": "PreToolUse", "additionalContext": "\n\n".join(texts)}


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or "agent_id" in event:
            return
        hook = event.get("hook_event_name")
        output = None
        if hook == "SessionStart" and sys.argv[1:] in (["1"], ["2"]):
            output = restore_instructions(event, int(sys.argv[1]))
        elif hook == "UserPromptSubmit":
            save_instructions(event)
        elif hook == "PostToolUse":
            record_tool(event)
        elif hook == "PreToolUse":
            output = pre_tool_use(event)
        if hook in ("UserPromptSubmit", "PostToolUse") and projects_session():
            context = edit_state(event, lambda state: live_updates(event, state, None))
            if context:
                output = {"hookEventName": hook, "additionalContext": context}
        if output:
            print(json.dumps({"hookSpecificOutput": output}))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        return


if __name__ == "__main__":
    main()
