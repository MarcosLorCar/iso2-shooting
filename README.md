# Fusilamiento de ISO II

Simulador de preguntas de Ingeniería del Software II. Puedes combinar bancos de distintos cursos y grupos, filtrar por tema y elegir entre práctica con corrección inmediata, examen cronometrado o repaso de fallos.

## En el navegador

Abre el [simulador web](https://marcoslorcar.github.io/iso2-shooting/). La configuración inicial propone 50 preguntas en 45 minutos y resta un tercio de acierto por fallo en el examen. El navegador guarda tu tema y el historial de respuestas para el repaso.

## En el escritorio

Descarga o clona el repositorio. Necesitas Python 3.10 o posterior con Tkinter.

- **Windows** · Abre `lanzar.bat`.
- **Linux y macOS** · Desde la carpeta del proyecto, ejecuta `./lanzar.sh`. En Debian o Ubuntu, el paquete `python3-tk` proporciona Tkinter.

La aplicación sincroniza el catálogo automáticamente cuando hay conexión. Para estudiar sin conexión, utiliza los bancos de la copia local y los que hayas descargado en la caché. Añade `--offline` al comando de inicio para desactivar la conexión.

## Aportar preguntas

- **Desde GitHub (1 paso)** · Abre el [formulario Aportar preguntas](https://github.com/MarcosLorCar/iso2-shooting/issues/new?template=add-questions.yml), elige el curso y pega o arrastra tu archivo (`.txt` o `.md`); el grupo se detecta automáticamente desde los IDs de las preguntas. El bot valida el banco, añade las preguntas nuevas si ese curso y grupo ya existen y abre el PR automáticamente (o comenta los errores y cierra la issue).
- **Con un agente de IA** · Pásale [ADD_QUESTIONS.md](ADD_QUESTIONS.md) o su [versión en texto](https://raw.githubusercontent.com/MarcosLorCar/iso2-shooting/main/ADD_QUESTIONS.md). La guía orienta la conversión, validación y apertura del PR.
- **Comprobador previo (opcional)** · En la pestaña «Aportar preguntas» del simulador web tienes el enlace directo al formulario y un comprobador desplegable para depurar errores de formato en vivo antes de enviar.

Cada PR de preguntas incluye únicamente los archivos de `preguntas/<curso>/`. Añade el grupo o autor al banco (y la fuente si procede). GitHub Pages genera el catálogo a partir de los bancos publicados.

## Publicación y validación

GitHub Pages se configura con **GitHub Actions** como origen. Para que el bot de issues abra PRs, habilita **Allow GitHub Actions to create and approve pull requests** en la configuración de Actions y crea la etiqueta `add-questions`.

Para validar los bancos y ejecutar las pruebas desde la raíz del proyecto:

```sh
python3 scripts/build_catalog.py --check
python3 -m unittest discover -s tests
```

## Créditos

- Rodrigo Muñoz Martín y David Calzado Olmo, autores de `simulador-tests-uni`, distribuido con licencia MIT. Marcos Loro figura en el aviso de copyright de esta adaptación.
- Banco de ISO II del curso 2023-24. [RedBed24/ISoII_2324](https://github.com/RedBed24/ISoII_2324)
- Bancos del curso 2025-26. [DiegoOliverOrtiz/Simuladores-Ex-menes-ESI](https://github.com/DiegoOliverOrtiz/Simuladores-Ex-menes-ESI)
