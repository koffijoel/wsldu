@echo off
rem wsldu launcher for Windows: runs wsldu.pyz, next to this file, inside a WSL distribution. https://github.com/koffijoel/wsldu
rem Nothing is installed in Linux. Set WSLDU_DISTRO to use another distribution than the default one.
setlocal
where wsl.exe >nul 2>nul || (echo wsldu: WSL is not installed. Run: wsl --install& exit /b 1)
set "WSL=wsl.exe"
if defined WSLDU_DISTRO set "WSL=wsl.exe -d %WSLDU_DISTRO%"
set "HERE=%~dp0"
set "HERE=%HERE:\=/%"
set "PYZ="
for /f "usebackq delims=" %%i in (`%WSL% -e wslpath -u "%HERE%wsldu.pyz" 2^>nul`) do set "PYZ=%%i"
if not "%PYZ:~0,1%"=="/" (echo wsldu: no usable WSL distribution. List them with: wsl -l -v& exit /b 1)
%WSL% -e python3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul
if not "%errorlevel%"=="0" (echo wsldu: this distribution needs python3 3.9 or newer. On Ubuntu or Debian: sudo apt install python3& exit /b 1)
%WSL% -e env WSLDU_MANAGED=scoop python3 "%PYZ%" %*
exit /b %errorlevel%
