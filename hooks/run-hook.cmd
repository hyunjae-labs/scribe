: << 'CMDBLOCK'
@echo off
REM Cross-platform polyglot wrapper.
REM On Windows: cmd.exe runs the batch portion below.
REM On Unix:    the shell skips the batch block and runs the case statement.

if "%~1"=="" (
    echo run-hook.cmd: missing script name >&2
    exit /b 1
)

set "HOOK_DIR=%~dp0"
set "SCRIPT=%~1"

set "PY_FILE="
if "%SCRIPT%"=="session-start" set "PY_FILE=session_start.py"
if "%SCRIPT%"=="session-start-shared" set "PY_FILE=session_start_shared.py"
if "%SCRIPT%"=="pre-compact"   set "PY_FILE=pre_compact.py"
if "%SCRIPT%"=="stop"          set "PY_FILE=stop.py"
if "%SCRIPT%"=="session-end"   set "PY_FILE=session_end.py"

if "%PY_FILE%"=="" (
    echo run-hook.cmd: unknown script %SCRIPT% >&2
    exit /b 1
)

python "%HOOK_DIR%%PY_FILE%"
exit /b %ERRORLEVEL%
CMDBLOCK

# Unix: run python directly.
case "$0" in */*) SCRIPT_DIR="${0%/*}" ;; *) SCRIPT_DIR="." ;; esac
case "$1" in
  session-start) exec python3 "${SCRIPT_DIR}/session_start.py" ;;
  session-start-shared) exec python3 "${SCRIPT_DIR}/session_start_shared.py" ;;
  pre-compact)   exec python3 "${SCRIPT_DIR}/pre_compact.py" ;;
  stop)          exec python3 "${SCRIPT_DIR}/stop.py" ;;
  session-end)   exec python3 "${SCRIPT_DIR}/session_end.py" ;;
  *) echo "run-hook.cmd: unknown script $1" >&2; exit 1 ;;
esac
