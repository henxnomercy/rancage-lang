@echo off
REM Build and install the RANCAGE VS Code extension (.vsix).
REM Usage:  build-vsix.cmd            -> package + install
REM         build-vsix.cmd package    -> package only
setlocal
cd /d "%~dp0"

echo [1/2] Packaging rancage-lang.vsix ...
call npx --yes @vscode/vsce package --no-yarn --skip-license -o rancage-lang-0.1.0.vsix || goto :error
echo   -> rancage-lang-0.1.0.vsix

if /I "%~1"=="package" goto :done

echo [2/2] Installing into VS Code ...
call code --install-extension rancage-lang-0.1.0.vsix --force || goto :error
echo Reload VS Code (Ctrl+Shift+P -> "Developer: Reload Window") to activate.

:done
echo Done.
exit /b 0

:error
echo BUILD/INSTALL FAILED.
exit /b 1
