@echo off
rem 吹雪桌宠启动器: 优先打包版 exe, 没有则回退开发模式
set "ROOT=%~dp0"
set "PKG=%ROOT%dist\FubukiPet-win32-x64\FubukiPet.exe"
if exist "%PKG%" (
  start "" "%PKG%"
) else (
  cd /d "%ROOT%pet"
  start "" "%ROOT%pet\node_modules\electron\dist\electron.exe" "%ROOT%pet"
)