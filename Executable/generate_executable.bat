:: generate executable file
::
:: Install the same dependency groups as the CI build job (source,exec) first.
:: The test group pulls in chardet, which requests prefers over charset_normalizer.
:: chardet would then be bundled into the EXE although it is not listed in
:: ALLOWED_THIRD_PARTY_PACKAGES, and its mypyc extensions make PyInstaller emit
:: hidden import warnings that fail this build.
:: Restore the full development environment afterwards with setup.bat (no arguments).

@echo off

call "%~dp0..\setup.bat" "source,exec"
if errorlevel 1 exit /b 1

poetry run python generate_executable.py
set BUILD_RESULT=%ERRORLEVEL%

echo.
echo Environment now holds only main,source,exec - run setup.bat to restore all groups.
exit /b %BUILD_RESULT%
::pause
