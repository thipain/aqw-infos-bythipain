# AQW Sniffer (protótipo)

Detecta o AQW aberto por **qualquer cliente** (launcher oficial, Ruffle/Aquastar,
Skua, Grimoire...) e coleta inventário, banco e casa **só escutando** o tráfego.
Nada é enviado ao servidor e a senha nunca passa pelo app.

> Aviso: os Termos da Artix (6.2) proíbem software que colete dados do jogo.
> A escuta passiva não é visível ao servidor, mas o uso é por sua conta.

## Instalação (uma vez)
1. Instale o Npcap: https://npcap.com (deixe marcado "WinPcap API-compatible mode" e **desmarcado**
   "Restrict Npcap driver's access to Administrators only", assim o app não precisa de administrador).
2. Dependências já ficam em `.venv` (`python -m venv .venv` + `pip install -r requirements.txt`).

## Aplicativo (recomendado)
Abra **`dist\AQW Infos\AQW Infos.exe`** (não pede administrador). A pasta `dist\AQW Infos`
inteira é o app: para levar a outro PC, copie a pasta toda. É uma janela
própria do Windows; os dados ficam em `Documentos\AQW Infos` (capturas, exports do banco e o
script do Skua). Para gerar o .exe de novo: `powershell -File build.ps1`.

### Telas
- **Destaques, Itens, Conquistas**: o que a captura encontrou; conquistas que faltam (lista da wiki).
- **Reputação**: rank de cada facção (chega no login, junto do inventário).
- **Histórico**: diferença entre duas capturas (itens, quantidades, classes, reputação, gold).
- **Farm ao vivo**: kills, gold, XP, class points, drops e quests por hora; progresso das
  quests aceitas e aviso de item no limite. Só lê o que o jogo já manda.
- **Planejador**: lê a página do item na wiki (merge ou quest que dá o item) e marca o que você já tem.
- **Dailies**: checklist com reset à meia-noite de Nova York (horário do servidor).
- **Equipamento, Limpeza, Sazonais**: melhor bônus por espaço, espaço usado/duplicados e
  eventos do mês (calendário montado das páginas de evento da wiki).
- **Wiki**: busca e leitura da AQW Wiki dentro do app, com tradução.

O log de debug (`--debug`) não grava e-mail nem IP da conta.

## Interface no navegador (desenvolvimento)
Dê dois cliques em **`AQW Infos.bat`**: ele abre
http://127.0.0.1:8765 no navegador, com as abas Destaques, Itens e Captura.

## Banco (via script do Skua)
Desde o cliente AQW 5.0 o banco vem por HTTPS (`api/char/bank`), que a escuta não lê.
No Skua, carregue e rode `skua\AQWInfos_ExportarBanco.cs`: ele chama `Bank.Load()`, lê
`world.bankinfo.items` e salva em `Documentos\AQW Infos\exports`. Com o app aberto, o
banco é importado sozinho (para a captura ao vivo ou para a última captura do personagem).

## Uso pelo terminal
PowerShell, nesta pasta:

```powershell
.\.venv\Scripts\python -m aqw_sniffer --debug
```

1. Abra o AQW e entre no personagem (inventário é capturado no login).
2. Abra o Banco.
3. Abra o inventário da Casa.
4. `Ctrl+C` → salva em `capturas/<personagem>/captura_*.json`.

`--debug` grava as mensagens do servidor em `capturas/debug_*.jsonl` (sem nada
enviado pelo cliente), para descobrirmos os nomes exatos dos comandos.

## Limitação
Se o cliente Ruffle usar um **proxy público remoto** (ex.: aqw-on-browser com
proxy da Cloudflare), a conexão com a Artix não sai da sua máquina e não dá
para capturar. Launchers com ponte local (Aquastar, Headless Skua) funcionam.

## Cache e pacote da wiki
As páginas da wiki ficam em `Documentos\AQW Infos\wiki-cache\wiki.db` (SQLite, só título e
conteúdo comprimidos). Página com mais de 3 dias aparece na hora e é atualizada em segundo plano.

Para o app já sair com a wiki guardada, gere o pacote antes do `build.ps1` (ele entra sozinho no app):

```powershell
.\.venv\Scripts\python tools\build_wiki_pack.py --seed "$env:USERPROFILE\Documents\AQW Infos\wiki-cache\wiki.db" --pack
```

O script baixa devagar (1 página por segundo), salva o progresso e continua de onde parou se for
interrompido. Na primeira abertura o app junta o pacote ao `wiki.db` em segundo plano.

## Teste sem o jogo
```powershell
.\.venv\Scripts\python tests\test_offline.py
```
