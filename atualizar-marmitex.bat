@echo off
cd /d "%~dp0"
title Marmitex B2B - Atualizar
if exist ".env" goto envOk
echo [ERRO] Arquivo .env nao encontrado nesta pasta.
echo Coloque os arquivos novos NA MESMA PASTA da instalacao (o .env e os backups ficam aqui).
pause
exit /b 1
:envOk
rem Atualiza para a versao nova: backup, monta de novo e reinicia. O .env e o banco continuam os mesmos.
docker info >nul 2>&1
if not errorlevel 1 goto dockerOk
echo Abrindo o Docker Desktop...
start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
set /a tentativas=0
:esperaDocker
timeout /t 5 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 goto dockerOk
set /a tentativas+=1
if %tentativas% lss 36 goto esperaDocker
echo [ERRO] O Docker Desktop nao iniciou. Abra o Docker Desktop manualmente e tente de novo.
pause
exit /b 1
:dockerOk
echo 1/3 Backup antes de atualizar...
docker compose up -d db backup >nul 2>&1
timeout /t 5 /nobreak >nul
docker compose exec -T backup /ops/backup.sh
if errorlevel 1 goto semBackup
echo 2/3 Montando a versao nova (pode levar alguns minutos)...
docker compose up -d --build
if errorlevel 1 goto falhou
echo 3/3 Aguardando o sistema ficar pronto (o banco e atualizado sozinho)...
set /a tentativas=0
:esperaApi
curl.exe -s -f -o nul http://localhost:8080/api/v1/health/ready
if not errorlevel 1 goto pronto
set /a tentativas+=1
if %tentativas% geq 100 goto demorou
timeout /t 3 /nobreak >nul
goto esperaApi
:pronto
start "" http://localhost:8080
echo.
echo Atualizacao concluida. Suas senhas (.env), dados e backups continuam os mesmos.
pause
exit /b 0
:semBackup
echo [ERRO] Nao foi possivel fazer o backup. Nada foi atualizado.
echo Rode o "iniciar-marmitex", confira se o sistema abre e tente de novo.
pause
exit /b 1
:demorou
echo [AVISO] O sistema esta demorando para responder.
echo Veja o que aconteceu com:  docker compose logs --tail 50 backend
pause
exit /b 1
:falhou
echo [ERRO] Nao foi possivel montar a versao nova. Seus dados nao foram alterados.
echo Veja OPERACAO.md, secao 6, ou mande a mensagem de erro.
pause
exit /b 1
