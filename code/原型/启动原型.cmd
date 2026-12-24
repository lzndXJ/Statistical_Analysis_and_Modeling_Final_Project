@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
node -e "process.exit(Number(process.versions.node.split('.')[0]) < 20 ? 1 : 0)" >nul 2>&1
if errorlevel 1 (
  echo Please install Node.js 20 or newer and try again.
  pause
  popd
  exit /b 1
)
if not defined PREDICTION_PYTHON if exist ".venv\Scripts\python.exe" set "PREDICTION_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined PROTOTYPE_PORT set "PROTOTYPE_PORT=8787"
echo Open http://127.0.0.1:%PROTOTYPE_PORT%/ after startup. Keep this window open.
node "%~dp0server.mjs" --port "%PROTOTYPE_PORT%"
if errorlevel 1 (
  echo Check the port and the project files. See README.md for help.
  pause
  popd
  exit /b 1
)
popd
