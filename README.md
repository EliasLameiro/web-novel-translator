# Novel Translator

<!-- Write here what the app is for and how it was made. -->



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
