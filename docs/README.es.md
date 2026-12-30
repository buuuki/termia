# Termia

Termia es un gestor de conexiones SSH y espacios de trabajo de terminal para Linux.
Reúne sesiones locales y remotas, espacios de trabajo guardados y transferencias
de archivos en terminales VTE integrados con GTK 4.

Este README describe `0.6.6-beta`. Sigue la validación y la publicación
en [#613](https://github.com/buuuki/termia/issues/613).

![Termia con varias sesiones SSH integradas](../img/termia-screenshot.png)

[English](../README.md) · [Català](README.ca.md) · [Hoja de ruta](../ROADMAP.md)

## Características

- Terminales locales y SSH con pestañas, paneles divididos y ventanas separables.
  Usa `Ctrl+Shift+flechas` para moverte entre paneles de Termia; `Ctrl+flechas`
  queda disponible para aplicaciones del terminal como tmux.
- La opción **Personalizar prompt local** está activada por defecto para Bash.
  Si un comando termina fuera de foco, emiten pulsos la pestaña, el borde del
  panel y la barra de estado. El ✓ verde o el ! rojo sigue visible hasta que vuelves al terminal.
- Conexiones organizadas en grupos anidados, favoritos y conexiones recientes.
  Eliminar una conexión guardada requiere confirmación.
  El sidebar de conexiones empieza oculto; usa su botón de cabecera para mostrarlo.
  Los paneles laterales de conexiones y Notas recuerdan su ancho entre sesiones.
  Sus separadores nativos se pueden arrastrar hasta los bordes para ocultar
  un panel, sin mínimos fijos ni máximos porcentuales.
- Selector nativo de claves SSH privadas al crear o editar una conexión.
- En la rama de desarrollo 0.6.7, crea perfiles reutilizables con **+** en las
  preferencias de **Terminal**. Puedes personalizar los colores, la fuente, la barra
  de estado y el prompt local de Bash. Cada valor que dejes sin tocar hereda
  el de **Por defecto**. Asigna el perfil al editar una conexión SSH o un
  terminal local guardado.
  Abre **Apariencia de este terminal…** desde el menú contextual para cambiar
  sus colores, el tamaño de letra o la barra de estado. El selector muestra
  **Por defecto**, el perfil activo o **Personalizada** si has retocado los
  ajustes de ese terminal. **Guardar como perfil…** selecciona el nuevo perfil
  en ese panel. Conserva los ajustes visuales propios del perfil seleccionado
  y tus cambios. Los demás ajustes siguen heredándose de **Por defecto**.
  Si el tamaño de letra es personalizado, `Ctrl++` y `Ctrl+-` solo lo cambian
  en el panel activo durante esa sesión. Si es heredado, cambian el tamaño
  de **Por defecto** y el de todos los paneles que lo heredan.
  En las preferencias de **Terminal**, la papelera elimina el perfil seleccionado
  y devuelve sus asignaciones a **Por defecto** al guardar. Con **Por defecto**
  seleccionado, puedes restablecer la fuente y los colores de terminal del tema activo.
  Para transferir estos perfiles, marca **Apariencias de terminal** junto con
  las conexiones o terminales locales que los usan. Al borrar la configuración
  se eliminan todos los perfiles de apariencia, los snippets y sus categorías.
  Las notas se conservan.
- Eliminar un perfil de terminal local guardado requiere confirmación.
- Contraseña opcional en los perfiles de terminal local. Activa el atajo de envío
  en las preferencias y pulsa `Ctrl+P` (predeterminado) cuando `sudo` la solicite;
  el panel activo recibe su contraseña guardada, con Enter opcional.
  El atajo no detecta solicitudes de contraseña. La protección depende de
  Seguridad; consulta la [compatibilidad](STORAGE_MIGRATIONS.md) antes de actualizar.
- Espacios de trabajo guardados y restauración opcional de la sesión anterior.
- Arrastra un terminal acoplado desde su barra de estado. Suéltalo
  sobre otro panel de la misma pestaña para intercambiarlos, o mantén el puntero
  sobre otra pestaña hasta que se abra y suéltalo en el borde resaltado para
  moverlo allí como split. Puedes asignar atajos de intercambio en las
  preferencias de teclado.
- Usa **Minimizar terminal** en la barra de estado para ocultar un split
  mientras la sesión sigue activa. Abre el menú con el icono de cuadrícula
  de su pestaña y selecciona el terminal para recuperarlo, o arrástralo
  desde ese menú hasta el borde de un panel de la misma pestaña o de otra.
- Para fusionar pestañas, arrastra la de origen y mantén el puntero sobre la
  de destino. Baja al terminal y suelta en el borde resaltado. Las sesiones
  activas y sus paneles se trasladan juntos. Suelta en la barra para reordenar
  o en el escritorio para abrir la pestaña en una ventana aparte con cabecera.
- Elige **Desacoplar panel** en el menú de tres puntos de un terminal activo
  para moverlo a su propia ventana. Si era el único panel, su pestaña sale
  de la ventana principal. También puedes soltar el panel sobre el escritorio
  si este acepta la suelta. Para volver a acoplarlo a una pestaña, arrastra
  el punto de conexión al borde resaltado. Arrastra el texto de estado o la
  zona vacía de la barra para mover la ventana.
- Usa **Plegar contenido del terminal** en la barra de estado de un split
  desacoplado flotante para mantener la sesión activa en una ventana compacta.
  Usa **Restaurar contenido del terminal** para recuperar la altura anterior.
  También puedes volver a acoplar el split mientras está plegado.
- Cada barra de estado muestra el nombre de la conexión y un indicador de
  estado con color; al pasar el ratón se ven los detalles del proceso o error.
  Los terminales locales muestran Iniciando, En ejecución o Finalizado y usan
  Finalizar terminal / Abrir terminal. Tras finalizar manualmente el único
  terminal de una pestaña que permanece abierta, Abrir terminal (local) o
  Conectar (SSH) inicia una sesión nueva en ese panel. Desconectar un split
  sigue eliminándolo; se conserva la opción de cerrar la pestaña automáticamente.
  El menú de tres puntos ofrece Finalizar terminal o Desconectar. El icono ↑
  oculta la barra y la flecha circular abre o reconecta una sesión finalizada.
  Un panel desacoplado no tiene cabecera. Su barra de estado incluye los
  controles para minimizar, maximizar o restaurar, y cerrar la ventana.
  Cada acción tiene una ayuda.
  Cuando está oculta, ↓ en la esquina superior derecha del terminal muestra
  la barra de ese panel. Preferencias de terminal reúne la visibilidad inicial
  de la barra y la opción del botón ↓, activada por defecto.
- Copia automática al terminar de seleccionar texto del terminal,
  activada por defecto y configurable en Preferencias generales. El aviso confirma la copia
  e indica los caracteres, incluidos espacios y saltos de línea, cuando el
  portapapeles acepta el texto. Un clic en otra zona quita el resaltado sin perder la copia.
- Por defecto, Termia pide confirmación al pegar texto con saltos de línea.
  Puedes cambiarlo en Preferencias generales. Revisa el destino antes de pegar.
  La vista previa identifica el panel local o muestra el nombre de la conexión
  SSH, `usuario@servidor` y el puerto. Termia no detecta otras conexiones SSH
  que abras desde el intérprete de comandos. El editor se puede redimensionar
  y usa la fuente, el tamaño y los colores del panel. El contador de líneas
  se actualiza al editar. Para confirmar, pulsa Pegar, que recibe el foco inicial.
  En el editor, Enter inserta una línea y Tab lleva a los botones.
  Cancelar o Escape no envían nada. Con la protección activada, el botón central
  pega texto incluso en aplicaciones del terminal que gestionan el ratón.
- Subidas SCP y explorador SFTP nativo con transferencias y cancelación.
- Snippets reutilizables con categorías, ámbito, variables y atajos;
  los comandos se previsualizan antes de enviarlos.
- Notas personales o asociadas a servidores, con guardado automático,
  categorías e importación/exportación. Haz clic derecho en una pestaña para
  renombrar, eliminar, clonar, guardar o cerrarla; el editor conserva el estado
  de guardado y la fecha de modificación. Instala y activa el complemento Notes para abrir **Herramientas → Notas**.
  Termia conserva las notas guardadas al desactivar o retirar el complemento.
  Su panel lateral se oculta en cada apertura y puedes mostrarlo con su botón de cabecera.
  El cursor de inserción sigue el color del texto del editor. Cambia los colores
  con los selectores de la barra; arrastrar un color sobre la nota no lo inserta.
- Datos de conexión locales con cifrado opcional mediante contraseña maestra.
- [Transferencia selectiva de configuración](#transferencia-de-configuración)
  entre perfiles de Termia e importación independiente desde Ásbrú YAML.
- Historial de conexiones y complementos opcionales de Estadísticas y SFTP.
- Apariencia y atajos configurables; interfaz en castellano, catalán e inglés.
  Atajos se abre en una ventana independiente para seguir usando los terminales;
  los cambios se aplican al guardar y sus botones muestran las combinaciones completas.

**Retron** está disponible en **General → Tema**: superficies
oscuras opacas, bordes coloreados sutiles de 1px, esquinas de 10px e iluminación
suave en paneles y pestañas activos. Claro y Oscuro usan las variantes del tema
integrado de GTK; Sistema sigue el escritorio. No cambian los ajustes del
escritorio. Cada tema guarda sus propios colores de texto y fondo del terminal;
Retron empieza con texto Solarized y el fondo oscuro del sidebar (`#182231`).
Puedes cambiarlos cuando quieras desde las
preferencias del terminal: se guardan para el tema seleccionado. Los colores
del editor de Notas siguen siendo independientes.
Retron añade espacio interior al terminal y una barra de título tenue sin
halo luminoso.

Los botones de icono de la barra de título y del listado de servidores se
realzan sin recuadro. Retron aplica el mismo estilo a las X y al selector de
pestañas. El fondo de la pestaña seleccionada destaca más que el de la pestaña
bajo el puntero.

Con Retron activo, abre el editor de apariencia desde **Herramientas**, la cuadrícula de la barra de
título, o desde **General**. Ambos accesos abren la misma ventana.
**Campos de texto → Componente con foco** permite ajustar los bordes y halos de entradas
de texto y numéricas. Personalizar el borde con foco sustituye el contorno cian
fijo; conserva un borde o halo visible para navegar con teclado. Notas tiene
su propio componente.
Puedes cambiar el estilo común o un componente y estado;
marca la casilla de una propiedad para personalizarla. Los bordes, fondos
lisos o con gradiente y hasta tres halos se previsualizan al momento.
Aplicar es temporal; Guardar conserva el perfil. **Guardar como…** crea una
configuración con nombre y permite seguir editando. El selector Configuración
ofrece los perfiles guardados, la apariencia actual sin nombre y Retron original.
Guardar actualiza el perfil seleccionado; al cambiar con ajustes pendientes se
puede guardar, descartar o cancelar. Renombrar y confirmar Eliminar actualizan
la colección al momento; eliminar conserva la apariencia actual. Se admiten
hasta 32 perfiles con nombres únicos de 1–64 caracteres.
Cancelar, Escape y cerrar deshacen los ajustes de apariencia desde la apertura
o el último Guardar/Guardar como; no deshacen nombres guardados ni eliminaciones.
Restaurar valores puede cancelarse hasta guardar y Retron original siempre está
disponible. El editor conserva su legibilidad
y las alertas su aspecto independiente; los demás temas no cambian.
El fondo VTE es liso, sin difuminado ni cambios en la paleta ANSI. Un fondo
Retron explícito prevalece temporalmente sobre las preferencias independientes
de Terminal/Notas mientras Retron está activo. Consulta el
[almacenamiento del perfil](STORAGE_MIGRATIONS.md#retron-appearance-profile).

Retron también aplica su estilo a los marcos de ventanas secundarias y los contenedores
compartidos de Notas, snippets, SFTP, preferencias y registros del actualizador. Los
colores del editor de Notas son independientes; los diálogos del portal del escritorio
pueden conservar el tema del sistema.

Diagnósticos, Estadísticas, SCP, SFTP, Consulta DNS y Notes se distribuyen por
separado. Abre **Complementos** y pulsa **Descargar e instalar**.
Termia verifica la firma del catálogo y comprueba la suma del paquete con la
del catálogo firmado. Activa el complemento y pulsa **Guardar** para usarlo de
inmediato. Al reinstalar un complemento, el reemplazo se aplica al reiniciar y
conserva su estado de activación. En las compilaciones de desarrollo, pulsa
la papelera de un complemento instalado para programar su desinstalación.
Puedes seguir usando Termia hasta que lo reinicies. Al reiniciar, Termia mueve
el paquete instalado a la papelera del sistema y conserva los datos y las
preferencias de activación del perfil.

La versión anterior `0.6.5-beta` ofrecía Diagnósticos, Estadísticas, SCP y SFTP
desde una lista integrada e incluía su propio editor de Notas. Para usar el editor
externo en `0.6.6-beta`, instala y activa **Notes** desde
**Complementos**. Consulta DNS necesita el comando local `dig` para DNS y
`whois` para WHOIS.

La ventana puede redimensionarse y permanece disponible mientras usas los
terminales. Los plugins se ejecutan con los permisos de Termia. Instala solo
plugins de confianza.

Con el plugin instalado y activado, **Herramientas** abre
**Diagnóstico de Termia**, una ventana independiente
compartida por las ventanas del mismo proceso. Separa CPU, memoria residente,
hilos y descriptores de Termia y sus hijos locales, y muestra sesiones, terminales
VTE y clientes SSH. Solo supervisa mientras está abierta, aproximadamente cada cinco
segundos. El historial está desactivado mientras su sección está plegada, como
al abrir la ventana. Desplegarlo inicia una nueva captura de hasta 60 lecturas en
memoria; plegarlo detiene su registro y actualización. No contacta ni mide servidores remotos.
Un núcleo equivale al 100% de CPU; sumar memoria residente puede contar páginas
compartidas varias veces. Los clientes SSH no garantizan autenticación ni conexión
remota. Los posibles huérfanos se detectan mediante identidades conservadas o hijos
observados durante la supervisión; no cubre todos los procesos históricos.
Las medidas no disponibles aparecen como un guion. No recoge órdenes, variables
de entorno ni credenciales, y no termina procesos.

Con SCP activado, **Enviar ficheros al servidor** aparece en los menús del
servidor y del terminal SSH. Desactivarlo cancela selecciones y envíos pendientes.
Estadísticas conserva su preferencia e historial al desactivarlo o eliminarlo.

### Túneles SSH

Abre **Herramientas → Túneles SSH** o haz clic derecho en una conexión SSH
guardada y elige **Crear túnel SSH** para preseleccionarla. Busca por nombre
de conexión, usuario, host, puerto SSH o grupo. Las coincidencias aparecen
en la lista con su destino y grupo; selecciona una conexión si hay varias.
Indica un puerto local libre y el servidor y
puerto de destino, y pulsa **Iniciar túnel**. Si un servicio web escucha en el
puerto 80 del propio servidor SSH, usa `127.0.0.1` y `80` como destino y
`8080` como puerto local. Cuando esté activo, abre `http://127.0.0.1:8080`
en tu equipo.

El puerto local solo es accesible desde tu equipo. El servidor SSH abre
la conexión con el destino y debe permitir el reenvío TCP. Termia usa los
datos guardados y los archivos de hosts conocidos predeterminados de OpenSSH.
La clave del servidor debe ser de confianza de antemano. Se admiten
contraseñas guardadas y claves explícitas, predeterminadas o del agente.
Los archivos de configuración de OpenSSH, incluidas opciones como `ProxyJump`,
y los avisos interactivos de autenticación quedan fuera del alcance.

Cerrar la ventana de túneles o una pestaña de terminal deja el túnel activo.
Para cerrarlo, pulsa **Detener túnel** o sal de Termia. Los túneles se borran
al salir.

## Estado de la versión

El enlace de descarga y las órdenes de la etiqueta estarán disponibles cuando
se publique `0.6.6-beta`. Hasta entonces, usa la [página de `0.6.5-beta`](https://github.com/buuuki/termia/releases/tag/v0.6.5-beta).
Consulta el [registro de cambios](../CHANGELOG.md#066-beta---2026-12-09)
para ver las novedades desde esa versión. El
[cierre inesperado de GTK/Wayland #499](https://github.com/buuuki/termia/issues/499) sigue en observación.

Antes de actualizar, cierra Termia y haz una copia de seguridad del perfil.
Tras actualizar, comprueba la activación de los complementos que utilizas.
Si necesitas volver a la versión anterior, guarda por separado tus datos más
recientes y restaura la copia previa a la actualización. Consulta la
[compatibilidad del almacenamiento](STORAGE_MIGRATIONS.md#schema-inventory)
para versiones anteriores y limitaciones de cada formato.

## Instalar en Ubuntu 24.04 o posterior

Paquete Debian:
[termia_0.6.6.beta-1_all.deb](https://github.com/buuuki/termia/releases/download/v0.6.6-beta/termia_0.6.6.beta-1_all.deb).

```bash
sudo apt install ./termia_0.6.6.beta-1_all.deb
```

APT instala las dependencias necesarias, el lanzador y el icono.
Abre **Termia** desde el menú de aplicaciones o ejecuta `termia`.

### Ejecutar desde el código fuente

```bash
git clone https://github.com/buuuki/termia.git
cd termia
./scripts/termia-setup.sh install
python3 run_termia.py
```

El script comprueba las dependencias e instala un lanzador para el usuario.
Admite los gestores de paquetes de Debian/Ubuntu/Linux Mint, Fedora y Arch.
Reinicia Termia solo cuando termine correctamente; repítelo si mueves el checkout.
Usa `./scripts/termia-setup.sh uninstall` para quitar el lanzador conservando los datos.

Pulsa con el botón derecho en el icono de Termia del dock o de la cuadrícula
de aplicaciones de GNOME y elige **Nueva instancia**. Si comparte el mismo
perfil, la segunda instancia será de solo lectura. En instalaciones desde
el código, repite `./scripts/termia-setup.sh install` para actualizar el lanzador.

En Preferencias generales, **Claro** y **Oscuro** usan la apariencia integrada
de GTK, independientemente del tema del escritorio. **Sistema** sigue el
escritorio y **Retron** aplica sus estilos propios. No cambia la configuración
del escritorio.

### Requisitos

Python 3.10+, GTK 4, GtkSourceView 5 y el namespace VTE para GTK 4 `Vte 3.91`.
Termia se prueba en Ubuntu 24.04 y 26.04.
Ubuntu 22.04 y anteriores no proporcionan el VTE para GTK 4 necesario.

## Actualizaciones

**`0.6.0-beta.3` y `0.6.0-beta.4` requieren una primera actualización manual a una versión PATCH posterior.**
Haz una copia del perfil, cierra Termia e instala el nuevo .deb sobre el anterior.
No hace falta desinstalar primero.

Para un checkout limpio, una vez publicada la etiqueta:

```bash
git status --short
git fetch https://github.com/buuuki/termia.git tag v0.6.6-beta
git merge --ff-only v0.6.6-beta
./scripts/termia-setup.sh install
```

Detente si el primer comando muestra cambios locales o el merge no puede avanzar
mediante fast-forward. Completa el setup antes de reiniciar y consulta la
[compatibilidad de datos](STORAGE_MIGRATIONS.md) antes de volver a una versión anterior.

Acerca de se abre con la versión de la aplicación. En una copia de desarrollo,
muestra la versión de desarrollo, la rama (si existe) y el commit corto cuando
Git responde. Las instalaciones publicadas muestran la versión oficial.

Desde 0.6.1-beta, **Acerca de → Buscar actualizaciones** detecta versiones de
mantenimiento beta/RC posteriores de la misma serie MAJOR.MINOR, incluidas
versiones estables posteriores. Las instalaciones estables solo reciben estables.

El actualizador verifica las descargas y revisa las dependencias antes de instalar.
Las instalaciones compatibles desde Git o Debian pueden usar la autorización
administrativa nativa para los paquetes necesarios. Git requiere un checkout limpio
de una release en main o en su etiqueta; las ramas de desarrollo y cambios locales
se actualizan manualmente. En casos no compatibles se conserva el enlace oficial.
Deja terminar la instalación y reinicia Termia; no actualiza revisiones exclusivamente
Debian de la misma versión de la aplicación.

## Ayuda y pruebas aisladas

En el lado izquierdo de la cabecera principal aparecen, por este orden, los botones de barra lateral, menú principal y nueva pestaña. Abre **Ayuda** desde el menú principal para consultar los flujos de uso y tus atajos.
Elige **Novedades** en Ayuda para ver la versión instalada, los resúmenes de
funciones y correcciones y el enlace a las notas de la versión. Selecciona una
función en la lista lateral para saber qué ha cambiado y cómo acceder a ella, y ver su demostración o captura en la misma ventana independiente, si está disponible, mientras sigues utilizando Termia. Una versión
anunciada abre el diálogo una vez por perfil con permisos de escritura al
instalar o actualizar. Los resúmenes y las demostraciones incluidas funcionan
sin conexión. El enlace a las notas completas abre el navegador.
Gestiona Estadísticas y SFTP en **Complementos**. Los cambios de activación se
aplican al pulsar **Guardar**. Instala el explorador desde la misma ventana. SFTP
respeta tu preferencia anterior hasta que guardes una elección para el plugin.
Desactivarlo cierra sus exploradores y cancela sus transferencias.

Para probar un checkout con un perfil vacío o una copia separada de algunos datos:

```bash
./scripts/run_test_instance.sh --fresh
./scripts/run_test_instance.sh --fresh --copy-current-config review
```

Al copiar, el lanzador siempre crea un destino privado nuevo, incluso sin
`--fresh`. Ignora `TERMIA_TEST_DATA_DIR` y rechaza enlaces, archivos de datos
de ambas generaciones a la vez y recuperaciones pendientes. Evita editar
el perfil de origen durante la copia.

Ambos comandos crean un perfil aislado nuevo y mantienen intacto el habitual.
El segundo copia conexiones, notas, preferencias, historial de conexiones,
estadísticas y registro de depuración desde las ubicaciones XDG habituales.
No copia los perfiles de apariencia Retron ni la última sesión guardada, y no
utiliza `TERMIA_CONFIG_DIR` ni `TERMIA_STATE_DIR` para localizar el perfil de origen.
Las copias pueden contener credenciales y datos privados. Aislar el perfil no
impide conectarse a los servidores guardados; usa datos ficticios para las pruebas.
El lanzador muestra las rutas de configuración y estado del perfil. Los archivos
permanecen después de cerrar Termia; elimina el perfil de prueba cuando no lo necesites.
Consulta
[CONTRIBUTING.md](../CONTRIBUTING.md) para las comprobaciones y el diagnóstico.

## Transferencia de configuración

En la rama de desarrollo 0.6.7, abre **Importar/Exportar → Exportar configuración**.
Elige una o varias categorías para guardarlas en un único archivo JSON. Puedes
seleccionar conexiones SSH y grupos, terminales locales, espacios de trabajo,
snippets y sus categorías, apariencias de terminal y preferencias de aplicación
y terminal. Un perfil completo y desbloqueado permite exportar incluso desde una
ventana de solo lectura. Si el perfil está cifrado, el archivo usa la contraseña
maestra actual del origen. El texto plano y la ofuscación heredada permiten
leer los datos sin contraseña.

En un destino con permiso de escritura, elige **Importar/Exportar → Importar configuración**.
Introduce la contraseña de origen si se solicita. Todas las categorías disponibles
aparecen marcadas. Revisa las cantidades y los avisos y desmarca lo que quieras
conservar. **Cada lista marcada sustituye a la local. Una lista vacía la borra.**
Por ejemplo, si importas dos conexiones y tenías diez, te quedarán dos.
El destino conserva su modo de almacenamiento, su contraseña maestra y los
ajustes del atajo de envío de contraseña. Se mantienen la combinación de
teclas, su activación y el envío automático de Enter.

Exporta fuera del perfil y de sus copias de migración. Si las preferencias
cambian mientras Termia pide la contraseña, vuelve a abrir el perfil antes
de editarlo. Si falló la carga de notas, recupera el acceso y vuelve a abrir
el perfil antes de cambiar la contraseña. Al importar preferencias, los
atajos deben ser texto. Si quedan estadísticas de un servidor eliminado,
se bloquea reutilizar su identificador cuando no se puede verificar su identidad.

Si transfieres un espacio de trabajo o un snippet vinculado a una conexión SSH,
exporta también la conexión. Al importar puedes desmarcar las conexiones para
usar una local si coinciden el identificador, el servidor, el usuario y el
puerto. Si Termia no puede comprobarlo, vuelve a exportar con las conexiones
originales. Si falta un perfil de apariencia, Termia avisa y puede usar
**Por defecto**.

Al instalar Notas aparece una séptima opción para las notas y sus categorías,
incluso si desactivas el complemento. Puedes seleccionarla sola o junto con
otras. Incluye las conexiones SSH originales para verificar los vínculos.
Las notas y categorías sin vínculo verificable pasan a ser personales.

Al exportar Notas, Termia guarda los borradores pendientes y mantiene abierto
el editor. Si no puede guardar algún borrador, cancela toda la exportación.

Guarda los borradores antes de importar Notas. Si Termia detecta un cambio
externo en el perfil de destino antes de guardar un borrador, bloquea la
escritura y mantiene abierto el editor. Si la propia aplicación guarda un
borrador al confirmar la importación, la vista previa queda desactualizada.
Vuelve a abrir **Importar configuración** para revisar las cantidades
actualizadas sin reiniciar Termia.

**Importar configuración** también admite exportaciones antiguas de Notas,
incluso sin el complemento. Si están cifradas, usa su contraseña original.
Termia guarda una copia de las notas existentes antes de reemplazarlas.
Omite Notas para conservar el contenido local.
Las notas y categorías de
servidores eliminados pasan a ser personales. La exportación de configuración
omite el historial, las estadísticas, la última sesión, los preajustes de Retron,
la activación y el código de los complementos y los archivos de claves privadas.
Para recuperar el perfil completo, cierra Termia y guarda una copia aparte de
los [directorios de configuración y estado](STORAGE_MIGRATIONS.md#configuration-transfer).

Antes de migrar `connections.json` a `data.json`, Termia guarda copias locales
de los archivos originales disponibles. Conservan su protección original aunque
actives el cifrado después. Consulta la [guía de migración](STORAGE_MIGRATIONS.md#data-file-migration-and-downgrade)
antes de abrir el mismo perfil con una versión anterior.

## Datos y seguridad

La configuración y las notas se guardan en `~/.config/termia/`; el historial y
las estadísticas, en `~/.local/state/termia/`. Haz una copia antes de actualizar.
Las credenciales y exportaciones pueden contener contraseñas legibles si no se
cifran. En **Seguridad** puedes elegir entre texto plano y cifrado.
Recomendamos cifrar las conexiones y las notas. Guarda bien la contraseña
maestra porque Termia no puede recuperarla.

Antes de cambiar la protección, Termia comprueba los archivos que va a
reescribir. Si el perfil ha cambiado en disco, la ventana pasa a solo lectura.
Vuelve a abrir el perfil y revisa los cambios antes de intentarlo de nuevo.
Si hay una recuperación pendiente, [conserva el perfil y el diario](STORAGE_MIGRATIONS.md#configuration-replacement-recovery).

La opción de ofuscación heredada solo aparece en los perfiles que ya la usan.
Los datos ofuscados se pueden leer sin contraseña. Si guardas otro modo, no
podrás volver a elegir la ofuscación. Puedes seguir importando conexiones
desde archivos ofuscados antiguos sin cambiar la protección del perfil de destino.

Trata los comandos de inicio guardados y las plantillas del prompt de Bash de
las configuraciones importadas como configuración ejecutable. Termia no registra los comandos del
terminal, su salida ni las pulsaciones. Consulta [SECURITY.md](../SECURITY.md)
para el almacenamiento, las exportaciones y las actualizaciones.

El explorador SFTP admite los datos guardados, claves del agente SSH o por defecto
y contraseñas; no admite alias de OpenSSH, ProxyJump, proveedores de claves físicas
ni MFA interactivo. No sobrescribe destinos existentes y puede dejar archivos o
directorios parciales al cancelar o fallar una transferencia. Verifica las huellas
de hosts desconocidos antes de aceptarlas; los cambios de clave se rechazan.

## Crear un paquete Debian

Desde la raíz del repositorio en Ubuntu 24.04+ o un sistema Debian compatible:

```bash
sudo apt build-dep .
dpkg-buildpackage -us -uc -b
```

El paquete se crea en el directorio padre como `termia_0.6.6~beta-1_all.deb`.
Una compilación local es independiente del archivo oficial de la release
y no tiene necesariamente la misma suma de comprobación.

## Documentación

- [Contribución y validación](../CONTRIBUTING.md)
- [Versionado](VERSIONING.md) y [migraciones de datos](STORAGE_MIGRATIONS.md)
- [Arquitectura](architecture/overview.md)

## Licencia

[GNU GPL v3.0 o posterior](../LICENSE). El sistema operativo proporciona las
dependencias por separado; consulta los [avisos de terceros](../THIRD_PARTY_NOTICES.md).
