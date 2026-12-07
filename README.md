# Promos do Corvo — Estúdio de Reels & Vitrine Link na Bio

Projeto independente para geração de Reels 9:16, capas, legendas e vitrine Link na Bio (`docs/`) do `@promo.corvo`.

## Instalação (uma única vez)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Gerar novo episódio (ex.: `#05`)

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

## Re-sincronizar do Linktree

```powershell
.\.venv\Scripts\python.exe gerar_post.py --import-linktree https://linktr.ee/promodocorvo
```

## Publicar a vitrine grátis no GitHub Pages

1. Suba esta pasta para um repositório **público** no GitHub.
2. Em **Settings -> Pages**, selecione **Deploy from a branch**, branch `main` e pasta `/docs`.
3. Coloque a URL gerada na bio do `@promo.corvo`.
