@echo off
title 抖音视频提取器
setlocal
echo ==============================
echo    抖音视频提取器 - 无水印
echo ==============================
echo.
echo 使用方法: 手机抖音里点 分享 - 复制链接
echo 然后在这里粘贴复制的内容, 回车即可
echo.

:loop
set "share="
set /p share=粘贴分享内容(直接回车退出): 
if not defined share goto end
echo.
"E:\py项目\python.exe" "D:\douyin-extractor\extractor.py" "%share%"
echo.
echo ------------------------------
goto loop

:end
echo 再见~
ping -n 2 127.0.0.1 >nul
