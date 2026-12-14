@echo off
rem Launch Jinni from anywhere: add this folder to PATH, then just type `jinni`.
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m jinni %*
