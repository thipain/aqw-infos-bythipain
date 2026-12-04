/*
name: AQW Infos - Exportar Banco
description: Carrega o banco e salva os itens em Documentos\AQW Infos\exports para o app AQW Infos importar. Só lê: não move, equipa nem vende nada.
tags: aqw infos, bank, export
*/
using System;
using System.IO;
using Skua.Core.Interfaces;

public class AQWInfosExportarBanco
{
    public void ScriptMain(IScriptInterface bot)
    {
        bot.Log("[AQW Infos] Carregando o banco...");
        bot.Bank.Load();

        // GetGameObject sem tipo devolve o valor já em JSON (itens crus do jogo).
        string items = bot.Flash.GetGameObject("world.bankinfo.items");
        string count = bot.Flash.GetGameObject("world.myAvatar.iBankCount");
        string name = bot.Flash.GetGameObject("world.myAvatar.objData.strUsername");

        if (string.IsNullOrWhiteSpace(items) || items == "null" || items == "[]")
        {
            bot.Log("[AQW Infos] O banco veio vazio. Abra o banco uma vez no jogo e rode o script de novo.");
            return;
        }

        string dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "AQW Infos", "exports");
        Directory.CreateDirectory(dir);
        string file = Path.Combine(dir, $"banco_{DateTime.Now:yyyyMMdd_HHmmss}.json");

        string json =
            "{\"source\":\"skua\"," +
            $"\"exportedAt\":\"{DateTime.Now:yyyy-MM-ddTHH:mm:ss}\"," +
            $"\"character\":{(string.IsNullOrWhiteSpace(name) ? "null" : name)}," +
            $"\"bankCount\":{(string.IsNullOrWhiteSpace(count) ? "null" : count)}," +
            $"\"items\":{items}}}";

        // Grava em .tmp e renomeia, para o app nunca ler um arquivo pela metade.
        File.WriteAllText(file + ".tmp", json);
        File.Move(file + ".tmp", file);
        bot.Log($"[AQW Infos] Banco exportado ({count} itens): {file}");
    }
}
