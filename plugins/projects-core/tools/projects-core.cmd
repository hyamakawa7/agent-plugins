@echo off
setlocal EnableExtensions DisableDelayedExpansion

if not defined CLAUDE_CODE_GIT_BASH_PATH goto installed
for %%B in ("%CLAUDE_CODE_GIT_BASH_PATH%") do (
    if /i "%%~dpB"=="%SystemRoot%\System32\" goto installed
    if /i "%%~dpB"=="%SystemRoot%\SysWOW64\" goto installed
    if /i "%%~dpB"=="%SystemRoot%\Sysnative\" goto installed
    if exist "%%~fB" (
        set "git_bash=%%~fB"
        goto run
    )
)

:installed
for %%B in (
    "%ProgramFiles%\Git\bin\bash.exe"
    "%ProgramFiles(x86)%\Git\bin\bash.exe"
    "%LocalAppData%\Programs\Git\bin\bash.exe"
) do (
    if exist "%%~B" (
        set "git_bash=%%~B"
        goto run
    )
)

for /f "delims=" %%G in ('"%SystemRoot%\System32\where.exe" git.exe 2^>nul') do (
    for %%B in ("%%~dpG..\bin\bash.exe") do (
        if exist "%%~fB" (
            set "git_bash=%%~fB"
            goto run
        )
    )
)
exit /b 0

:run
set "ERRORLEVEL="
"%git_bash%" "%~dp0projects-core" %*
exit /b %ERRORLEVEL%
