@echo off
rem Launch Khadim from anywhere: add this folder to PATH, then just type `khadim`.
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m khadim %*
