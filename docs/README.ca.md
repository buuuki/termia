# Termia

Termia és un gestor de connexions SSH i espais de treball de terminal per a Linux.
Reuneix sessions locals i remotes, espais de treball desats i transferències de
fitxers en terminals VTE integrats amb GTK 4.

Aquest README descriu `0.6.6-beta`. Segueix-ne la validació i la publicació
a [#613](https://github.com/buuuki/termia/issues/613).

![Termia amb diverses sessions SSH integrades](../img/termia-screenshot.png)

[English](../README.md) · [Castellà](README.es.md) · [Full de ruta](../ROADMAP.md)

## Funcionalitats

- Terminals locals i SSH amb pestanyes, panells dividits i finestres separables.
  Fes servir `Ctrl+Shift+fletxes` per moure't entre panells de Termia;
  `Ctrl+fletxes` queda disponible per a aplicacions del terminal com tmux.
- La personalització de l'indicador d'ordres local està activada per defecte
  per a Bash. Si una ordre acaba fora de focus, la pestanya, la vora del panell
  i la barra d'estat fan pulsacions. El ✓ verd o el ! vermell es manté fins que tornes al terminal.
- Connexions organitzades en grups imbricats, preferits i connexions recents.
  Eliminar una connexió desada requereix confirmació.
  La barra lateral de connexions comença oculta; mostra-la amb el botó de capçalera.
  Les barres laterals de connexions i Notes recorden l’amplada entre sessions.
  Els separadors nadius es poden arrossegar fins als extrems per amagar
  un panell, sense mínims fixos ni màxims percentuals.
- Selector nadiu de claus SSH privades en crear o editar una connexió.
- A la branca de desenvolupament 0.6.7, crea perfils reutilitzables amb **+** a
  les preferències de **Terminal**. Pots personalitzar els colors, el tipus de lletra, la barra
  d’estat i el prompt local de Bash. Cada valor que deixis intacte hereta el
  de **Per defecte**. Assigna el perfil en editar una connexió SSH o un
  terminal local desat.
  Obre **Aparença d’aquest terminal…** des del menú contextual per canviar
  els colors, la mida de lletra o la barra d’estat. El selector mostra
  **Per defecte**, el perfil actiu o **Personalitzada** si has retocat els
  ajustos d’aquest terminal. **Desa com a perfil…** selecciona el perfil nou
  en aquest panell. Conserva els ajustos visuals propis del perfil seleccionat
  i els teus canvis. La resta d’ajustos s’hereten de **Per defecte**.
  Si la mida de lletra és personalitzada, `Ctrl++` i `Ctrl+-` només la canvien
  al panell actiu durant aquesta sessió. Si és heretada, canvien la mida
  de **Per defecte** i la de tots els panells que l’hereten.
  A les preferències de **Terminal**, la paperera elimina el perfil seleccionat
  i retorna les assignacions a **Per defecte** quan deses. Amb **Per defecte**
  seleccionat, pots restablir el tipus de lletra i els colors del terminal del tema actiu.
  Per transferir aquests perfils, marca **Aparences de terminal** juntament amb
  les connexions o els terminals locals que els fan servir. En esborrar la
  configuració s’eliminen tots els perfils d’aparença, els snippets i les seves
  categories. Les notes es conserven.
- Eliminar un perfil de terminal local desat requereix confirmació.
- Contrasenya opcional als perfils de terminal local. Activa la drecera d'enviament
  a les preferències i prem `Ctrl+P` (per defecte) quan `sudo` la demani;
  el panell actiu rep la seva contrasenya desada, amb Retorn opcional.
  La drecera no detecta peticions de contrasenya. La protecció depèn de
  Seguretat; consulta la [compatibilitat](STORAGE_MIGRATIONS.md) abans d'actualitzar.
- Espais de treball desats i restauració opcional de la sessió anterior.
- Arrossega un terminal acoblat des de la seva barra d’estat. Deixa’l
  anar sobre un altre panell de la mateixa pestanya per intercanviar-los, o
  mantén el punter sobre una altra pestanya fins que s’obri i deixa’l anar
  a la vora ressaltada per moure-l’hi com a panell dividit. Pots assignar
  les dreceres d’intercanvi a les preferències de teclat.
- Fes servir **Minimitza el terminal** a la barra d’estat per amagar un
  panell dividit mentre la sessió continua activa. Obre el menú amb la icona
  de quadrícula de la seva pestanya i selecciona el terminal per recuperar-lo,
  o arrossega’l des del menú fins a la vora d’un panell de la mateixa pestanya
  o d’una altra.
- Per fusionar pestanyes, arrossega la d’origen i mantén el punter sobre la de
  destinació. Baixa al terminal i deixa anar la pestanya a la vora ressaltada.
  Les sessions actives i els seus panells es mouen junts. Deixa anar la pestanya
  a la barra per reordenar-la o a l’escriptori per obrir-la en una finestra
  separada amb capçalera.
- Tria **Desacobla el panell** al menú de tres punts d’un terminal actiu per
  moure’l a una finestra pròpia. Si era l’únic panell, la seva pestanya surt
  de la finestra principal. També pots deixar anar el panell a l’escriptori si
  aquest accepta l’acció. Per tornar-lo a acoblar a una pestanya, arrossega
  el punt de connexió fins a la vora ressaltada.
  Arrossega el text d’estat o la zona buida de la barra per moure la finestra.
- Fes servir **Plega el contingut del terminal** a la barra d’estat d’un
  panell desacoblat flotant per mantenir la sessió activa en una finestra
  compacta. Fes servir **Restaura el contingut del terminal** per recuperar
  l’alçada anterior. També pots tornar a acoblar el panell plegat.
- Cada barra d'estat mostra el nom de la connexió i un indicador d'estat amb
  color; en passar-hi el ratolí es veuen els detalls del procés o error.
  Els terminals locals mostren Iniciant, En execució o Finalitzat i fan servir
  Finalitzar terminal / Obrir terminal. Després de finalitzar manualment l'únic
  terminal d'una pestanya que continua oberta, Obrir terminal (local) o
  Connectar (SSH) inicia una sessió nova en aquell panell. Desconnectar un split
  continua eliminant-lo; es conserva l'opció de tancar la pestanya automàticament.
  El menú de tres punts ofereix Finalitzar terminal o Desconnectar. La icona ↑
  amaga la barra i la fletxa circular obre o reconnecta una sessió finalitzada.
  Un panell desacoblat no té capçalera. La barra d’estat inclou els controls
  per minimitzar, maximitzar o restaurar, i tancar la finestra.
  Cada acció té una ajuda.
  Quan està amagada, ↓ a la cantonada superior dreta del terminal mostra la
  barra d'aquell panell. Preferències de terminal reuneix la visibilitat inicial
  de la barra i l'opció del botó ↓, activada per defecte.
- Còpia automàtica en acabar de seleccionar text del terminal,
  activada per defecte i configurable a Preferències generals. L'avís confirma la còpia i
  indica els caràcters, inclosos espais i salts de línia, quan el porta-retalls
  accepta el text. Un clic en una altra zona treu el ressaltat sense perdre la còpia.
- Per defecte, Termia demana confirmació en enganxar text amb salts de línia.
  Pots canviar-ho a Preferències generals. Revisa la destinació abans d'enganxar
  el text. La vista prèvia identifica el panell local o mostra el nom de la
  connexió SSH, `usuari@servidor` i el port. Termia no detecta altres connexions
  SSH que obris des de l'intèrpret d'ordres. Pots canviar la mida de la finestra.
  L'editor fa servir el tipus de lletra, la mida i els colors del panell.
  El comptador de línies s'actualitza mentre edites. Per confirmar, prem
  Enganxar, que rep el focus inicial.
  A l'editor, Retorn insereix una línia i Tab porta als botons.
  Cancel·lar o Escapament no envien res. Amb la protecció activada, el botó
  central enganxa text fins i tot en aplicacions del terminal que gestionen el ratolí.
- Pujades SCP i explorador SFTP nadiu amb transferències i cancel·lació.
- Snippets reutilitzables amb categories, àmbit, variables i dreceres;
  les ordres es previsualitzen abans d'enviar-les.
- Notes personals o associades a servidors, amb desament automàtic,
  categories i importació/exportació. Fes clic dret en una pestanya per
  reanomenar, eliminar, clonar, desar o tancar-la; l’editor conserva l’estat
  de desament i la data de modificació. Instal·la i activa el complement Notes per obrir **Eines → Notes**.
  Termia conserva les notes desades en desactivar o retirar el complement.
  La barra lateral s’oculta en cada obertura i pots mostrar-la amb el botó de capçalera.
  El cursor d’inserció segueix el color del text de l’editor. Canvia els colors
  amb els selectors de la barra; arrossegar un color sobre la nota no l’insereix.
- Dades de connexió locals amb xifratge opcional mitjançant contrasenya mestra.
- [Transferència selectiva de configuració](#transferència-de-configuració)
  entre perfils de Termia i importació independent des d’Ásbrú YAML.
- Historial de connexions i complements opcionals d'Estadístiques i SFTP.
- Aparença i dreceres configurables; interfície en català, castellà i anglès.
  Dreceres s’obre en una finestra independent per continuar fent servir els terminals;
  els canvis s’apliquen en desar i els botons mostren les combinacions completes.

**Retron** està disponible a **General → Tema**:
superfícies fosques opaques, vores de color subtils d'1px, cantonades de 10px
i il·luminació suau als panells i les pestanyes actius. Clar i Fosc fan servir
les variants del tema integrat de GTK; Sistema segueix l'escriptori. No canvien
els ajustos de l'escriptori. Cada tema desa els seus colors de text i fons del terminal;
Retron comença amb text Solarized i el fons fosc del panell lateral (`#182231`).
Pots canviar-los quan vulguis des de les
preferències del terminal: es desen per al tema seleccionat. Els colors de
l'editor de Notes continuen sent independents.
Retron afegeix espai interior al terminal i una barra de títol tènue sense
halo lluminós.

Els botons amb icona de la barra de títol i de la llista de servidors es
ressalten sense marc. Retron aplica el mateix estil a les X i al selector de
pestanyes. El fons de la pestanya seleccionada destaca més que el de la pestanya
sota el punter.

Amb Retron actiu, obre l’editor d’aparença des d’**Eines**, la quadrícula de la barra de títol,
o des de **General**. Tots dos accessos obren la mateixa finestra.
**Camps de text → Component amb focus** permet ajustar les vores i resplendors de les
entrades de text i numèriques. Personalitzar la vora amb focus substitueix el
contorn cian fix; conserva una vora o resplendor visible per navegar amb teclat.
Notes té el seu propi component.
Pots canviar l’estil comú o un component i estat; marca la casella
d’una propietat per personalitzar-la. Les vores, els fons llisos o amb degradat
i fins a tres resplendors es previsualitzen al moment. Aplica és temporal;
Desa conserva el perfil. **Desa com a…** crea una configuració amb nom i permet
continuar editant. El selector Configuració ofereix els perfils desats,
l’aparença actual sense nom i Retron original. Desa actualitza el perfil
seleccionat; en canviar amb ajustos pendents es pot desar, descartar o cancel·lar.
Canviar el nom i confirmar Suprimeix actualitzen la col·lecció al moment;
suprimir conserva l’aparença actual. S’admeten fins a 32 perfils amb noms únics
d’1–64 caràcters. Cancel·la, Escape i tancar desfan els ajustos d’aparença des de
l’obertura o l’últim Desa/Desa com a; no desfan noms desats ni supressions.
Restaura els valors es pot cancel·lar fins que es desa i Retron original sempre
està disponible. L’editor conserva la llegibilitat i les alertes el seu aspecte
independent; els altres temes no canvien. El fons VTE és llis, sense difuminat
ni canvis a la paleta ANSI. Un fons Retron explícit preval temporalment sobre
les preferències independents de Terminal/Notes mentre Retron està actiu.
Consulta l’[emmagatzematge del perfil](STORAGE_MIGRATIONS.md#retron-appearance-profile).

Retron també aplica el seu estil als marcs de finestres secundàries i als contenidors
compartits de Notes, snippets, SFTP, preferències i registres de l’actualitzador. Els
colors de l’editor de Notes són independents; els diàlegs del portal de l’escriptori
poden conservar el tema del sistema.

Diagnòstics, Estadístiques, SCP, SFTP, Consulta DNS i Notes es distribueixen
per separat. Obre **Complements** i prem **Descarrega i
instal·la**. Termia verifica la signatura del catàleg i comprova la suma del
paquet amb la del catàleg signat. Activa el complement i prem **Desa** per
utilitzar-lo de seguida. Quan reinstal·les un complement, el reemplaçament
s'aplica en reiniciar i en conserva l'estat d'activació. A les compilacions
de desenvolupament, prem la paperera d'un complement instal·lat per programar-ne
la desinstal·lació. Pots continuar fent servir el Termia fins que el reiniciïs.
En reiniciar, el Termia mou el paquet instal·lat a la paperera del sistema i
conserva les dades i les preferències d'activació del perfil.

La versió anterior `0.6.5-beta` oferia Diagnòstics, Estadístiques, SCP i SFTP
des d'una llista integrada i incloïa el seu propi editor de Notes. Per utilitzar
l'editor extern a `0.6.6-beta`, instal·la i activa **Notes** des
de **Complements**. Consulta DNS necessita l'ordre local `dig` per al DNS i
`whois` per al WHOIS.

La finestra es pot redimensionar i es manté disponible mentre fas servir els
terminals. Els plugins s'executen amb els permisos de Termia. Instal·la només
plugins de confiança.

Amb el plugin instal·lat i activat, **Eines** obre
**Diagnòstic de Termia**, una finestra independent compartida
per les finestres del mateix procés. Separa CPU, memòria resident, fils i descriptors
de Termia i els seus fills locals, i mostra sessions, terminals VTE i clients SSH.
Només supervisa mentre és oberta, aproximadament cada cinc segons. L’historial
està desactivat mentre la seva secció està plegada, com en obrir la finestra.
Desplegar-lo inicia una captura nova de fins a 60 lectures en memòria; plegar-lo
atura el registre i l’actualització del panell. No contacta ni mesura servidors remots. Un nucli equival
al 100% de CPU; sumar memòria resident pot comptar pàgines compartides diverses
vegades. Els clients SSH no garanteixen autenticació ni connexió remota.
Els possibles orfes es detecten amb identitats conservades o fills observats durant
la supervisió; no cobreix tots els processos històrics. Les mesures no disponibles
apareixen com un guió. No recull ordres, variables d’entorn ni credencials,
i no acaba processos.

Amb SCP activat, **Enviar fitxers al servidor** apareix als menús del servidor
i del terminal SSH. Desactivar-lo cancel·la les seleccions i els enviaments
pendents. Estadístiques conserva la preferència i l'historial en desactivar-lo
o eliminar-lo.

### Túnels SSH

Obre **Eines → Túnels SSH** o fes clic dret en una connexió SSH desada i
tria **Crea un túnel SSH** per preseleccionar-la. Cerca pel nom de la connexió,
usuari, host, port SSH o grup. Les coincidències apareixen a la llista amb
la destinació i el grup; selecciona una connexió si n'hi ha diverses.
Indica un port local lliure i el servidor i port de
destinació, i prem **Inicia el túnel**. Si un servei web escolta al port 80
del mateix servidor SSH, usa `127.0.0.1` i `80` com a destinació i `8080`
com a port local. Quan estigui actiu, obre `http://127.0.0.1:8080` al teu
equip.

El port local només és accessible des del teu equip. El servidor SSH obre
la connexió amb la destinació i ha de permetre el reenviament TCP. Termia
usa les dades desades i els fitxers d'amfitrions coneguts predeterminats
d'OpenSSH. La clau del servidor ha de ser de confiança prèviament. S'admeten
contrasenyes desades i claus explícites, predeterminades o de l'agent.
Els fitxers de configuració d'OpenSSH, incloses opcions com `ProxyJump`,
i els avisos interactius d'autenticació queden fora de l'abast.

Tancar la finestra de túnels o una pestanya de terminal deixa el túnel actiu.
Per tancar-lo, prem **Atura el túnel** o surt de Termia. Els túnels s'esborren
en sortir.

## Estat de la versió

L'enllaç de descàrrega i les ordres de l'etiqueta estaran disponibles quan
es publiqui `0.6.6-beta`. Fins aleshores, fes servir la [pàgina de `0.6.5-beta`](https://github.com/buuuki/termia/releases/tag/v0.6.5-beta).
Consulta el [registre de canvis](../CHANGELOG.md#066-beta---2026-12-09)
per veure les novetats des d'aquella versió. El
[tancament inesperat de GTK/Wayland #499](https://github.com/buuuki/termia/issues/499) segueix en observació.

Abans d'actualitzar, tanca Termia i fes una còpia de seguretat del perfil.
Després d'actualitzar, comprova l'activació dels complements que utilitzes.
Si has de tornar a la versió anterior, desa per separat les dades més recents
i restaura la còpia prèvia a l'actualització. Consulta la
[compatibilitat de l'emmagatzematge](STORAGE_MIGRATIONS.md#schema-inventory)
per a versions anteriors i les limitacions de cada format.

## Instal·lar a Ubuntu 24.04 o posterior

Paquet Debian:
[termia_0.6.6.beta-1_all.deb](https://github.com/buuuki/termia/releases/download/v0.6.6-beta/termia_0.6.6.beta-1_all.deb).

```bash
sudo apt install ./termia_0.6.6.beta-1_all.deb
```

APT instal·la les dependències necessàries, el llançador i la icona.
Obre **Termia** des del menú d'aplicacions o executa `termia`.

### Executar des del codi font

```bash
git clone https://github.com/buuuki/termia.git
cd termia
./scripts/termia-setup.sh install
python3 run_termia.py
```

L'script comprova les dependències i instal·la un llançador per a l'usuari.
Admet els gestors de paquets de Debian/Ubuntu/Linux Mint, Fedora i Arch.
Reinicia Termia només quan acabi correctament; repeteix-lo si mous el checkout.
Usa `./scripts/termia-setup.sh uninstall` per treure el llançador conservant les dades.

Fes clic amb el botó dret a la icona de Termia del dock o de la graella
d'aplicacions del GNOME i tria **Nova instància**. Si comparteix el mateix
perfil, la segona instància serà de només lectura. En instal·lacions des
del codi, repeteix `./scripts/termia-setup.sh install` per actualitzar el llançador.

A Preferències generals, **Clar** i **Fosc** fan servir l'aparença integrada
de GTK, independentment del tema de l'escriptori. **Sistema** segueix
l'escriptori i **Retron** aplica els seus estils propis. No canvia la configuració
de l'escriptori.

### Requisits

Python 3.10+, GTK 4, GtkSourceView 5 i l'espai VTE per a GTK 4 `Vte 3.91`.
El Termia es prova a Ubuntu 24.04 i 26.04.
Ubuntu 22.04 i anteriors no proporcionen el VTE per a GTK 4 necessari.

## Actualitzacions

**`0.6.0-beta.3` i `0.6.0-beta.4` requereixen una primera actualització manual a una versió PATCH posterior.**
Fes una còpia del perfil, tanca Termia i instal·la el nou .deb sobre l'anterior.
No cal desinstal·lar primer.

Per a un checkout net, un cop publicada l'etiqueta:

```bash
git status --short
git fetch https://github.com/buuuki/termia.git tag v0.6.6-beta
git merge --ff-only v0.6.6-beta
./scripts/termia-setup.sh install
```

Atura't si la primera ordre mostra canvis locals o el merge no pot avançar
mitjançant fast-forward. Completa el setup abans de reiniciar i consulta la
[compatibilitat de dades](STORAGE_MIGRATIONS.md) abans de tornar a una versió anterior.

Quant a s’obre amb la versió de l’aplicació. En una còpia de desenvolupament,
mostra la versió de desenvolupament, la branca (si en té) i el commit abreujat
quan Git respon. Les instal·lacions publicades mostren la versió oficial.

Des de 0.6.1-beta, **Quant a → Cerca actualitzacions** detecta versions de
manteniment beta/RC posteriors de la mateixa sèrie MAJOR.MINOR, incloses
versions estables posteriors. Les instal·lacions estables només reben estables.

L'actualitzador verifica les descàrregues i revisa les dependències abans d'instal·lar.
Les instal·lacions compatibles des de Git o Debian poden usar l'autorització
administrativa nadiua per als paquets necessaris. Git requereix un checkout net
d'una release a main o a la seva etiqueta; les branques de desenvolupament i canvis
locals s'actualitzen manualment. En casos no compatibles es conserva l'enllaç oficial.
Deixa acabar la instal·lació i reinicia Termia; no actualitza revisions exclusivament
Debian de la mateixa versió de l'aplicació.

## Ajuda i proves aïllades

Al costat esquerre de la capçalera principal hi ha, en aquest ordre, els botons de barra lateral, menú principal i pestanya nova. Obre **Ajuda** des del menú principal per consultar els fluxos d'ús i les dreceres.
Tria **Novetats** a Ajuda per veure la versió instal·lada, els resums de
funcions i correccions i l’enllaç a les notes de la versió. Selecciona una
funció a la llista lateral per saber què ha canviat i com accedir-hi, i veure'n la demostració o la captura a la mateixa finestra independent, si n'hi ha, mentre continues utilitzant Termia. Una versió anunciada
obre el diàleg un cop per perfil amb permisos d’escriptura en instal·lar o
actualitzar. Els resums i les demostracions incloses funcionen sense connexió.
L’enllaç a les notes completes obre el navegador.
Gestiona Estadístiques i SFTP des de **Complements**. Els canvis d’activació
s’apliquen en prémer **Desa**. Instal·la el navegador des de la mateixa finestra. SFTP
respecta la preferència anterior fins que desis una tria per al plugin.
Desactivar-lo tanca els navegadors i cancel·la les transferències.

Per provar un checkout amb un perfil buit o una còpia separada d'algunes dades:

```bash
./scripts/run_test_instance.sh --fresh
./scripts/run_test_instance.sh --fresh --copy-current-config review
```

En copiar, el llançador sempre crea una destinació privada nova, fins i tot
sense `--fresh`. Ignora `TERMIA_TEST_DATA_DIR` i rebutja enllaços, fitxers de
dades de totes dues generacions alhora i recuperacions pendents. Evita editar
el perfil d’origen durant la còpia.

Totes dues ordres creen un perfil aïllat nou i mantenen intacte l'habitual.
La segona copia connexions, notes, preferències, historial de connexions,
estadístiques i registre de depuració des de les ubicacions XDG habituals.
No copia els perfils d'aparença Retron ni l'última sessió desada, i no utilitza
`TERMIA_CONFIG_DIR` ni `TERMIA_STATE_DIR` per localitzar el perfil d'origen.
Les còpies poden contenir credencials i dades privades. Aïllar el perfil no
impedeix connectar-se als servidors desats; fes servir dades fictícies per a les proves.
El llançador mostra les rutes de configuració i estat del perfil. Els fitxers
romanen després de tancar Termia; elimina el perfil de prova quan no el necessitis.
Consulta
[CONTRIBUTING.md](../CONTRIBUTING.md) per a les comprovacions i el diagnòstic.

## Transferència de configuració

A la branca de desenvolupament 0.6.7, obre **Importar/Exportar → Exportar configuració**.
Tria una o més categories per desar-les en un sol fitxer JSON. Pots seleccionar
connexions SSH i grups, terminals locals, espais de treball, snippets i les
seves categories, aparences de terminal i preferències de l’aplicació i el
terminal. Un perfil complet i desbloquejat permet exportar fins i tot des d’una
finestra de només lectura. Si el perfil està xifrat, el fitxer fa servir la
contrasenya mestra actual de l’origen. El text pla i l’ofuscació heretada
permeten llegir les dades sense contrasenya.

En una destinació amb permís d’escriptura, tria **Importar/Exportar → Importar configuració**.
Introdueix la contrasenya d’origen si se’t demana. Totes les categories disponibles
apareixen marcades. Revisa les quantitats i els avisos i desmarca el que vulguis
conservar. **Cada llista marcada substitueix la local. Una llista buida l’esborra.**
Per exemple, si importes dues connexions i en tenies deu, te’n quedaran dues.
La destinació conserva el mode d’emmagatzematge, la contrasenya mestra i els
ajustos de la drecera per enviar la contrasenya desada. Es mantenen la combinació
de tecles, l’activació i l’enviament automàtic de Retorn.

Exporta fora del perfil i de les còpies de migració. Si les preferències
canvien mentre el Termia demana la contrasenya, torna a obrir el perfil abans
d’editar-lo. Si ha fallat la càrrega de notes, recupera l’accés i torna a obrir
el perfil abans de canviar la contrasenya. En importar preferències, les
dreceres han de ser text. Si queden estadístiques d’un servidor suprimit,
no se’n pot reutilitzar l’identificador quan no se’n pot verificar la identitat.

Si transfereixes un espai de treball o un snippet vinculat a una connexió SSH,
exporta també la connexió. En importar pots desmarcar les connexions per fer
servir una de local si coincideixen l’identificador, el servidor, l’usuari i el
port. Si el Termia no ho pot comprovar, torna a exportar amb les connexions
originals. Si falta un perfil d’aparença, el Termia t’avisa i pot fer servir
**Per defecte**.

Quan instal·les Notes apareix una setena opció per a les notes i les seves
categories, fins i tot si desactives el complement. Pots seleccionar-la sola
o amb altres opcions. Inclou les connexions SSH originals per verificar els
vincles. Les notes i categories sense un vincle verificable passen a ser personals.

En exportar Notes, el Termia desa els esborranys pendents i manté obert
l’editor. Si no pot desar algun esborrany, cancel·la tota l’exportació.

Desa els esborranys abans d’importar Notes. Si el Termia detecta un canvi
extern al perfil de destinació abans de desar un esborrany, bloqueja
l’escriptura i manté obert l’editor. Si l’aplicació mateixa desa un esborrany
en confirmar la importació, la previsualització queda desactualitzada.
Torna a obrir **Importar configuració** per revisar les quantitats actualitzades
sense reiniciar el Termia.

**Importar configuració** també admet exportacions antigues de Notes, fins
i tot sense el complement. Si estan xifrades, fes servir la contrasenya
original. Termia desa una còpia de les notes existents abans de reemplaçar-les.
Omet Notes per conservar el contingut local.
Les notes i categories dels
servidors eliminats passen a ser personals. L’exportació de configuració
omet l’historial, les estadístiques, l’última sessió, els preajustos de Retron,
l’activació i el codi dels complements i els fitxers de claus privades.
Per recuperar el perfil complet, tanca el Termia i desa una còpia a part dels
[directoris de configuració i estat](STORAGE_MIGRATIONS.md#configuration-transfer).

Abans de migrar `connections.json` a `data.json`, el Termia desa còpies locals
dels fitxers originals disponibles. Conserven la protecció original encara que
activis el xifratge més endavant. Consulta la [guia de migració](STORAGE_MIGRATIONS.md#data-file-migration-and-downgrade)
abans d’obrir el mateix perfil amb una versió anterior.

## Dades i seguretat

La configuració i les notes es desen a `~/.config/termia/`; l'historial i les
estadístiques, a `~/.local/state/termia/`. Fes una còpia abans d'actualitzar.
Les credencials i exportacions poden contenir contrasenyes llegibles si no es
xifren. A **Seguretat** pots triar entre text pla i xifratge.
Recomanem xifrar les connexions i les notes. Desa la contrasenya mestra en
un lloc segur perquè Termia no la pot recuperar.

Abans de canviar la protecció, el Termia comprova els fitxers que ha de
reescriure. Si el perfil ha canviat al disc, la finestra passa al mode de només
lectura. Torna a obrir el perfil i revisa els canvis abans de tornar-ho a provar.
Si hi ha una recuperació pendent, [conserva el perfil i el diari](STORAGE_MIGRATIONS.md#configuration-replacement-recovery).

L’opció d’ofuscació heretada només apareix als perfils que ja la fan servir.
Les dades ofuscades es poden llegir sense contrasenya. Si deses un altre mode,
no podràs tornar a triar l’ofuscació. Pots continuar important connexions
des de fitxers ofuscats antics sense canviar la protecció del perfil de destinació.

Tracta les ordres d’inici desades i les plantilles del prompt de Bash de les
configuracions importades com a configuració executable. Termia no registra les ordres del
terminal, la sortida ni les pulsacions. Consulta [SECURITY.md](../SECURITY.md)
per a l'emmagatzematge, les exportacions i les actualitzacions.

L'explorador SFTP admet les dades desades, claus de l'agent SSH o per defecte
i contrasenyes; no admet àlies d'OpenSSH, ProxyJump, proveïdors de claus físiques
ni MFA interactiva. No sobreescriu destinacions existents i pot deixar fitxers o
directoris parcials en cancel·lar o fallar una transferència. Verifica les empremtes
d'amfitrions desconeguts abans d'acceptar-les; els canvis de clau es rebutgen.

## Crear un paquet Debian

Des de l'arrel del repositori a Ubuntu 24.04+ o un sistema Debian compatible:

```bash
sudo apt build-dep .
dpkg-buildpackage -us -uc -b
```

El paquet es crea al directori pare com a `termia_0.6.6~beta-1_all.deb`.
Una compilació local és independent del fitxer oficial de la release
i no té necessàriament la mateixa suma de comprovació.

## Documentació

- [Contribució i validació](../CONTRIBUTING.md)
- [Versionat](VERSIONING.md) i [migracions de dades](STORAGE_MIGRATIONS.md)
- [Arquitectura](architecture/overview.md)

## Llicència

[GNU GPL v3.0 o posterior](../LICENSE). El sistema operatiu proporciona les
dependències per separat; consulta els [avisos de tercers](../THIRD_PARTY_NOTICES.md).
