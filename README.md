# Promos do Corvo — Estúdio de Reels & Vitrine Link na Bio

Projeto independente para geração de Reels 9:16, capas, legendas e vitrine Link na Bio (`docs/`) do `@promo.corvo`.

## Instalação (uma única vez)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Modo Visual (sem terminal — recomendado)

Dê duplo clique em **`Abrir Estudio Corvo.bat`** na pasta do projeto. O navegador abre o painel local em `http://127.0.0.1:8765` com:
* Formulário visual para criar novo episódio (vídeo + capa opcional + legenda + agendamento);
* Prévia do Reel 9:16, capa 1:1 e botão **Copiar Legenda**;
* Botão **Copiar Prompt Mesa + Golden Hour** para o Google Flow;
* Botão **Publicar no GitHub** com 1 clique (`git push` de `docs/`).

## Modo CLI (opcional) — Gerar novo episódio (ex.: `#05`)

```powershell
.\.venv\Scripts\python.exe gerar_post.py `
  --video "C:\caminho\do\video.mp4" `
  --ep 5 `
  --title "Luminária Magnética c/ Sensor" `
  --hook "Iluminação automática sem fios para setup, corredor ou guarda-roupa." `
  --price "R$ 49,90" `
  --category decor `
  --link "https://s.shopee.com.br/seu_link_aqui"
```

* Opcional `--cover "C:\caminho\foto_golden_hour.jpg"` para usar uma imagem pronta do Google Flow como capa 1:1 limpa.
* Opcional `--publish-at "2026-12-08T13:00:00-03:00"` para liberar o card automaticamente na vitrine no horário programado.

## Publicar a vitrine grátis no GitHub Pages

1. Suba esta pasta para um repositório **público** no GitHub.
2. Em **Settings -> Pages**, selecione **Deploy from a branch**, branch `main` e pasta `/docs`.
3. Coloque a URL gerada na bio do `@promo.corvo`.
