# Novel Translator

A web novel translator built with Claude, to test my Python skills and meet a personal need.

It translates with an AI model running on Ollama, to get the most faithful, high-quality translations of long chapters. A glossary fixes recurring mistakes in how terms are translated, both in existing and future chapters.

Many websites block automated access, so there's also a browser extension that takes the chapter you're reading in your own browser and sends it to the app to be translated.


## Getting started

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and [Ollama](https://ollama.com) running.

```powershell
ollama pull gemma3:12b
docker compose up --build -d
```

Open <http://localhost:8080>. The interface is in Spanish.

**Browser extension** (for sites that block importing by URL): open `chrome://extensions`, turn on developer mode,
click **Load unpacked** and select the `extension/` folder.

## Security

- There are no user accounts or passwords. Use it only on your own computer or home network, never exposed to the internet.
- Websites you visit can't change your data: the API only accepts changes from the app itself or the extension.
- API keys and account cookies are stored encrypted.
- It doesn't bypass anti-bot checks, paywalls or copy protection.
- Translate for your own reading only: novels are protected by copyright.

## License

[MIT](LICENSE)
