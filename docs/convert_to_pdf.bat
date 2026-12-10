@echo off
REM ─────────────────────────────────────────────────────────────────────────
REM  convert_to_pdf.bat
REM  Run this from the docs\ folder (or anywhere) to produce the PDF.
REM  Tries methods in order: pandoc → wkhtmltopdf → weasyprint (Python).
REM ─────────────────────────────────────────────────────────────────────────

SET DOCS=C:\Users\ANGEL PILLAI\OneDrive\Desktop\PROJECTS\AI-092-PS-113\docs
SET HTML=%DOCS%\AI-092-PS-113-Week1-Design.html
SET PDF=%DOCS%\AI-092-PS-113-Week1-Design.pdf
SET MD=%DOCS%\week1-design.md

echo.
echo === Attempting pandoc ===
where pandoc >nul 2>&1
IF %ERRORLEVEL%==0 (
    pandoc "%MD%" ^
      -o "%PDF%" ^
      --pdf-engine=xelatex ^
      -V geometry:a4paper,margin=1in ^
      -V mainfont="Times New Roman" ^
      -V fontsize=12pt ^
      -V linestretch=1.15 ^
      -V "footer-center=Axilia Jennifer B (2462320) | Aveepsa Hatua (2462319) | Ashwin Varghese (2462318)" ^
      -V pagestyle=fancy ^
      --variable colorlinks=true
    IF %ERRORLEVEL%==0 (
        echo SUCCESS: PDF written via pandoc+xelatex
        echo   %PDF%
        GOTO :done
    )
    echo   xelatex failed, trying pdflatex...
    pandoc "%MD%" ^
      -o "%PDF%" ^
      --pdf-engine=pdflatex ^
      -V geometry:a4paper,margin=1in ^
      -V fontsize=12pt ^
      -V linestretch=1.15 ^
      --variable colorlinks=true
    IF %ERRORLEVEL%==0 (
        echo SUCCESS: PDF written via pandoc+pdflatex
        echo   %PDF%
        GOTO :done
    )
    echo   pandoc PDF generation failed.
) ELSE (
    echo   pandoc not found, skipping.
)

echo.
echo === Attempting wkhtmltopdf ===
where wkhtmltopdf >nul 2>&1
IF %ERRORLEVEL%==0 (
    wkhtmltopdf ^
      --page-size A4 ^
      --margin-top 25.4mm ^
      --margin-right 25.4mm ^
      --margin-bottom 25.4mm ^
      --margin-left 25.4mm ^
      --footer-left "Axilia Jennifer B (2462320) | Aveepsa Hatua (2462319) | Ashwin Varghese (2462318)" ^
      --footer-right "Page [page] of [topage]" ^
      --footer-font-name "Times New Roman" ^
      --footer-font-size 9 ^
      --footer-line ^
      --header-right "AI-092 PS-113 — Week 1 System Design" ^
      --header-font-name "Times New Roman" ^
      --header-font-size 9 ^
      --header-line ^
      --enable-local-file-access ^
      "%HTML%" "%PDF%"
    IF %ERRORLEVEL%==0 (
        echo SUCCESS: PDF written via wkhtmltopdf
        echo   %PDF%
        GOTO :done
    )
    echo   wkhtmltopdf failed.
) ELSE (
    echo   wkhtmltopdf not found, skipping.
)

echo.
echo === Attempting weasyprint (Python) ===
python -c "import weasyprint" >nul 2>&1
IF %ERRORLEVEL%==0 (
    python -c "from weasyprint import HTML; HTML(filename=r'%HTML%').write_pdf(r'%PDF%')"
    IF %ERRORLEVEL%==0 (
        echo SUCCESS: PDF written via weasyprint
        echo   %PDF%
        GOTO :done
    )
    echo   weasyprint failed.
) ELSE (
    echo   weasyprint not installed.
    echo   Install with:  pip install weasyprint
)

echo.
echo ═══════════════════════════════════════════════════════════════
echo  All automatic methods failed.
echo  MANUAL OPTION (browser print-to-PDF):
echo    1. Open in Chrome/Edge:
echo       %HTML%
echo    2. Press Ctrl+P
echo    3. Destination: Save as PDF
echo    4. Paper size: A4
echo    5. Margins: None (margins are embedded in the HTML)
echo    6. Enable: Background graphics
echo    7. Click Save → save as AI-092-PS-113-Week1-Design.pdf
echo ═══════════════════════════════════════════════════════════════

:done
pause
