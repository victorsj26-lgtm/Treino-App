@echo off
REM Duplo clique para rodar o agente no Windows (deixe a janela aberta).
REM Para iniciar junto com o Windows: Win+R -> shell:startup -> cole um atalho deste arquivo.
cd /d %~dp0..
if not exist .venv (
  py -3 -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
)
.venv\Scripts\python -m radar auto
pause
