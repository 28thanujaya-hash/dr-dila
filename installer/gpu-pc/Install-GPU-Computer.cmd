@echo off
rem Dr. Dila: set up this PC as the GPU computer. Double-click this file.
rem It asks for administrator permission, then runs install-gpu-pc.ps1 next to it.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0install-gpu-pc.ps1\"'"
