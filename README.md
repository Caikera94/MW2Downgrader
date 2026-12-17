# MW2 (2009) Downgrader

Baixa da Steam os últimos arquivos 32-bit do Call of Duty: Modern Warfare 2 (2009), para que clients 32-bit como o IW4x continuem funcionando depois do update 64-bit. Os arquivos podem ir para uma pasta `downgrade` separada dentro da instalação da Steam (recomendado: as atualizações da Steam e o "Verificar integridade dos arquivos" não mexem nela), para qualquer outra pasta que você escolher, ou substituir os arquivos da própria instalação.

Inspirado no [MW3 Downgrader](https://github.com/GalvarinoDev/MW3Downgrader) de GalvarinoDev, que faz o mesmo para o Call of Duty: Modern Warfare 3 e o Plutonium. A ideia e boa parte da estrutura do programa vieram de lá.

## Download

Baixe o `MW2_Downgrader.exe` pronto na página de [Releases](../../releases/latest). Não precisa instalar Python nem nada; o DepotDownloader já vai dentro do `.exe`.

O Windows SmartScreen pode avisar que o arquivo não é assinado. Clique em **Mais informações** e depois em **Executar assim mesmo**.

Somente Windows 10 e 11.

## Como usar

1. Baixe o `MW2_Downgrader.exe` na página de Releases (ou compile, veja abaixo).
2. Rode o programa. Ele encontra a Steam e o MW2 (appid 10180 ou 10190) sozinho, ou pede o caminho.
3. Ele lê o cabeçalho do `iw4mp.exe` para saber se o executável é 32-bit (x86) ou 64-bit (x64).
4. Ele pergunta onde salvar o jogo 32-bit:
   1. pasta `downgrade` dentro da instalação da Steam (recomendado);
   2. outra pasta qualquer, até em outro disco: você digita o caminho ou, deixando vazio, escolhe numa janela do Windows. Se a pasta não existir, ele cria;
   3. por cima dos arquivos da própria instalação da Steam.
5. Ele procura os mapas das DLCs na pasta `zone` e pergunta se quer baixar as que faltam.
6. Aparece um QR code no console. Escaneie com o app Steam no celular.
7. Ele baixa os depots abaixo, copia tudo para a pasta escolhida e confere se o `iw4mp.exe` ficou 32-bit.
8. Instale ou aponte o IW4x para essa pasta e abra o jogo a partir dela, não pela Steam.

## Depots

| App | Depot | Manifest |
|---|---|---|
| 10180 | 10181 | 1821736774583109547 |
| 10180 | 10182 | 4063260329988186194 |
| 10180 | 10183 (inglês) | 8707803059832053468 |
| 10190 | 10184 | 908433931108303658 |

A sua conta Steam precisa ter o MW2.

## DLCs

| Pacote | App | Depot | Manifest | Mapas usados na detecção |
|---|---|---|---|---|
| Stimulus Package | 10190 | 10195 | 4404426848645331640 | `mp_complex`, `mp_compact`, `mp_storm`, `mp_abandon`, `mp_crash` |
| Resurgence Pack | 10190 | 10196 | 1027296475802215551 | `mp_strike`, `mp_vacant`, `mp_trailerpark`, `mp_fuel2`, `mp_overgrown` |

Se faltar algum mapa de um pacote, ele é oferecido para download. Dá para rodar a ferramenta numa instalação que já é 32-bit só para baixar as DLCs. Cada DLC precisa ter sido comprada na Steam; as que a conta não tiver falham no download e são puladas, sem atrapalhar o resto.

## Créditos

- Criado por **Caikera**.
- [DepotDownloader](https://github.com/SteamRE/DepotDownloader) por SteamRE (Licença MIT).
- Inspiração, estrutura e lógica de download e cópia vindas do [MW3 Downgrader](https://github.com/GalvarinoDev/MW3Downgrader) por GalvarinoDev (Licença MIT).

## Como compilar

Dê dois cliques no `compilar.bat`. Ele instala o PyInstaller, baixa o `DepotDownloader.exe` das releases oficiais do SteamRE e gera o `dist\MW2_Downgrader.exe` com o ícone `mw2.ico`.

## Licença

MIT
