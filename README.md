# AQW Sniffer (protótipo)

Detecta o AQW aberto por **qualquer cliente** (launcher oficial, Ruffle/Aquastar,
Skua, Grimoire...) e coleta inventário, banco e casa **só escutando** o tráfego.
Nada é enviado ao servidor e a senha nunca passa pelo app.

> Aviso: os Termos da Artix (6.2) proíbem software que colete dados do jogo.
> A escuta passiva não é visível ao servidor, mas o uso é por sua conta.

## Instalador completo (recomendado para quem só quer usar)
Baixe o **`AQW-Infos-Setup-<versão>.exe`** em [Releases](https://github.com/thipain/aqw-infos-bythipain/releases/latest) e rode. Ele pede administrador (por causa do Npcap) e:
1. copia o app para `Arquivos de Programas\AQW Infos`;
2. baixa um Python 3.11 só do app (em `AQW Infos\python`, não mexe em outro Python do PC);
3. instala as dependências (versões travadas em `installer\requirements-lock.txt`);
4. baixa o Npcap e abre o instalador dele já com "WinPcap API-compatible" ligado e **sem** a restrição a
   administradores (é só clicar em Instalar). Se o Npcap já estiver instalado, pula.

Cria atalho no Menu Iniciar (e na Área de Trabalho, se marcar). Precisa de internet durante a instalação.
Os dados continuam em `Documentos\AQW Infos` e não são apagados ao desinstalar.

Para gerar o instalador (precisa do Inno Setup 6: `winget install JRSoftware.InnoSetup`):

```powershell
powershell -File installer\build_installer.ps1 -Version 1.0.0
```

Sai em `release\AQW-Infos-Setup-1.0.0.exe`. Ao trocar a versão do Python ou do Npcap em
`installer\AQWInfos.iss`, atualize também o SHA-256 do arquivo (o download é conferido por ele).

## Instalação manual pelo código (uma vez por PC)
1. Instale o Python 3.10 ou mais novo: https://www.python.org/downloads/ (marque "Add python.exe to PATH").
2. Instale o Npcap: https://npcap.com (deixe marcado "WinPcap API-compatible mode" e **desmarcado**
   "Restrict Npcap driver's access to Administrators only", assim o app não precisa de administrador).
3. Dê dois cliques em **`instalar.bat`**: ele cria a pasta `.venv` e instala as dependências.

> A pasta `.venv`, o `dist` (o .exe) e o cache da wiki **não vão para o GitHub**. Por isso, num PC
> novo, abrir o `AQW Infos.bat` antes de instalar dava "O sistema não pode encontrar o caminho
> especificado". Agora o `AQW Infos.bat` roda o `instalar.bat` sozinho na primeira vez.

## Aplicativo (recomendado)
Direto do código: **`AQW Infos - janela.bat`**. Para gerar o .exe: `powershell -File build.ps1`
(instala o PyInstaller sozinho) e abra **`dist\AQW Infos\AQW Infos.exe`** (não pede administrador). A pasta `dist\AQW Infos`
inteira é o app: para levar a outro PC, copie a pasta toda. É uma janela
própria do Windows; os dados ficam em `Documentos\AQW Infos` (capturas, exports do banco e o
script do Skua). Para gerar o .exe de novo: `powershell -File build.ps1`.

### Telas
- **Destaques, Itens, Conquistas**: o que a captura encontrou; conquistas que faltam (lista da wiki).
- **Reputação**: rank de cada facção (chega no login, junto do inventário).
- **Histórico**: diferença entre duas capturas (itens, quantidades, classes, reputação, gold) e
  **Evolução do personagem**: gráficos por dia de gold, itens, classes e facções no rank 10, reputação e AC
  (passe o mouse para ver o valor do dia; "Ver tabela" mostra os números).
- **Personagens**: todas as contas capturadas lado a lado, busca de um item em todas elas (inventário,
  banco e casa) e os materiais do objetivo fixado em cada personagem, somados.
- **Combate**: medidor de dano da luta atual (DPS, maior golpe, críticos, erros, dano recebido, cura),
  últimas lutas, dano médio por classe (guardado em `combat_sessions.json`), vida do grupo e do Ultra boss.
  Avisos na tela, no overlay e com som: Counter Attack ("PARE de atacar"), HP baixo e os momentos de cada
  Ultra (marcas de HP e tempo da luta) definidos em `alerts` no `ultra_guide.json`. Matar o boss de um Ultra
  semanal marca a weekly sozinha.
- **Forge**: os enhancements de arma, elmo e capa da Forge com o efeito, a quest que libera, o que ela pede
  (nível, rank de Blacksmithing, quest anterior, itens) comparado com o que você tem, e quais já estão
  liberados (marcados sozinhos ao entregar a quest com a captura ligada, ou à mão).
- **Farm ao vivo**: kills, gold, XP, class points, reputação, drops e quests por hora; progresso das
  quests aceitas, chance de drop observada (~1 a cada N kills) e aviso de item no limite.
  - **Objetivo fixado**: no Planejador, "Fixar como objetivo do farm" mostra aqui quanto falta de cada
    material, quanto cai por hora e o tempo estimado.
  - **Avisos** (som, ícone piscando na barra de tarefas, notificação): quest pronta para entregar,
    material no limite, material do objetivo completo.
  - **Próximos ranks**: tempo até o próximo nível, rank da classe equipada e das facções que você está upando.
  - **Bônus equipados**: o bônus de gold/XP/CP/reputação que você usa agora e qual item seu dá mais.
  - **Mapas que mais rendem**: cada sessão ("Nova sessão" ou "Parar e salvar") é guardada em
    `farm_sessions.json` e somada por mapa.
  Só lê o que o jogo já manda.
- **Planejador**: lê a página do item na wiki (merge ou quest que dá o item) e marca o que você já tem.
  Avisa material que está no banco (quest só conta o inventário) e guarda "Seus planos" com o
  quanto falta de cada um ("Quase lá" a partir de 80%).
- **Dailies**: checklist com reset à meia-noite de Nova York (horário do servidor). Botão para escolher
  as quests da Daily Quest Board; com a captura ligada, a daily é marcada sozinha ao entregar a quest.
  "Adicionar semanais dos Ultras" põe na lista os Ultras semanais do guia, com o /join.
- **Busca rápida** (`Ctrl+K`): seus itens, telas, planejar um item ou buscar na wiki de qualquer lugar.
- **Ultras**: lista dos Ultra bosses (semanais, disponíveis, sazonais e antigos). Ao clicar num ultra:
  /join, nível, HP, requisito, comps recomendadas com as classes que você já tem marcadas, passo a
  passo da luta (ex.: o loop de taunt do Ultra Nulgath), o que não fazer e as mecânicas da wiki.
  O conteúdo fica em `aqw_sniffer/web/ultra_guide.json`; uma cópia em `Documentos\AQW Infos\ultra_guide.json` tem prioridade.
- **Classes**: qual classe sua usar para farm, solo, suporte e ultra (com rank), o enhancement que a
  própria classe recomenda no jogo x o que está nela, enhancement abaixo do seu level e um caminho
  sugerido de classes com "Como conseguir" (abre no Planejador). Os papéis vêm de
  `aqw_sniffer/web/class_guide.json` (sugestão da comunidade); uma cópia em `Documentos\AQW Infos\class_guide.json` tem prioridade.
- **Equipamento, Limpeza, Sazonais**: melhor bônus por espaço, espaço usado/duplicados e
  eventos do mês (calendário montado das páginas de evento da wiki), com o "último mês" de cada
  evento e as conquistas que faltam ligadas a ele.
- **Limpeza → O que dá para descartar**: cada item do inventário (menos classes e equipados) é conferido
  na página dele na wiki, pelas etiquetas do item (Rare, Seasonal, Pseudo-Rare, Special Offer, AC, Legend)
  e de cada lugar onde ele cai ou é vendido. Grupos: *Pode descartar* (há um jeito permanente e grátis de
  pegar de novo, e o jogo não marca como Seasonal/Event), *Só volta no evento*, *Pensar duas vezes* (custa
  AC, só para membro ou vai sair), *Conferir antes* (página não achada ou versões que não batem) e
  *Não descarte* (Rare). Na dúvida o item nunca vai para "Pode descartar". Materiais dos seus planos
  (Planejador) e do objetivo fixado saem de "Pode descartar".
- **Sazonais → Seus itens que não voltam**: inventário, banco e casa conferidos na wiki (Rare, os que vão
  sair e os sazonais agrupados pelo mês em que o evento volta).
- **Topo (HUD)**: nível, XP, gold, AC e quantos itens há no inventário (clique para abrir a Limpeza).
  Durante a captura ao vivo, item vendido, descartado ou levado ao banco sai da lista na hora.
- **Wiki**: busca e leitura da AQW Wiki dentro do app, com tradução.
- **Captura → Diagnóstico**: confere Npcap, permissão, placas de rede (e loopback), se o jogo está conectado,
  se a captura está recebendo mensagens e a pasta de dados, com o que fazer em cada problema.
  "Procurar atualização" olha a última release no GitHub e baixa o instalador novo.
- **Card da build** (Destaques, ao lado do visual): imagem com classe, equipamentos, enhancements, bônus
  somados e seu DPS médio com a classe, para baixar em PNG ou copiar.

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
Todos os testes de uma vez:
```powershell
.\.venv\Scripts\python tests\rodar_todos.py
```
