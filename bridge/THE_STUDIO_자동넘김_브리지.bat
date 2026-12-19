@echo off
chcp 65001 >nul
title THE STUDIO <-> AutoSlide 연동 브리지 (127.0.0.1:47625)
cd /d "%~dp0"

echo ==============================================================
echo  THE STUDIO <-> AutoSlide 실시간 연동 브리지
echo ==============================================================

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY goto :no_python

echo [1/2] Python 확인: %PY%
%PY% --version
if errorlevel 1 goto :no_python

echo.
echo [2/2] 브리지를 시작합니다. 이 창을 닫으면 연동이 끊어집니다.
echo       (방송 중에는 이 창을 최소화해 두세요.)
echo.
%PY% "%~dp0the_studio_bridge.py" %*
if errorlevel 1 (
  echo.
  echo [안내] 브리지가 정상적으로 끝나지 않았습니다. 위 메시지를 확인하세요.
  echo        - "이미 쓰고 있습니다" 가 나오면 브리지가 이미 실행 중입니다.
  echo        - 포트를 바꾸려면: the_studio_bridge.py --port 47625
  echo.
  pause
)
exit /b 0

:no_python
echo.
echo [안내] 이 PC에서 Python 3를 찾지 못했습니다.
echo.
echo  방법 1) Python 설치 (1회만):
echo    https://www.python.org/downloads/windows/ 에서 Python 3를 받아 설치할 때
echo    "Add python.exe to PATH" 를 반드시 체크하세요. 그 뒤 이 파일을 다시 더블클릭.
echo.
echo  방법 2) Python 없이 쓰기 (권장):
echo    GitHub 저장소의 Actions - build-bridge 결과물에서
echo    THE-STUDIO-AutoSlide-Bridge.exe 를 받아 이 폴더에 두고 더블클릭하세요.
echo.
pause
exit /b 1
