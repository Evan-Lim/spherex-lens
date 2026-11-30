#!/bin/bash
# usage: alive.sh <substring>  -> exit 0 if a python.exe with that substring in its command line runs
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*$1*' }) { exit 0 } else { exit 1 }"
