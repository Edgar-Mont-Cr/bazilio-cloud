### =========================================================================
    Preludio Dramático en La menor (Actividad 2 - Composición propia a dos manos)
    - Mano derecha (canal 1, clave de Sol): 32 tiempos melódicos con alteraciones
    - Mano izquierda (canal 2, clave de Fa): 32 tiempos con ostinato y silencios
    ========================================================================= ###

Main |:
    tempo 132

    ### Mano derecha: melodía barroca-romántica en clave de Sol (32 tiempos) ###
    canal 1
    clave "sol"
    instrumento "piano"
    MotivoDerecha A4 B4 C5 E5
    MotivoDerecha G#4 B4 D5 E5
    (:) {F5 E5 D5 C5 B4 D5 C5 B4}
    (:) {A4 C5 E5 A5 G#5 E5 A5}
    silencio

    ### Mano izquierda: bajo dramático en clave de Fa con silencios (32 tiempos) ###
    canal 2
    clave "fa"
    instrumento "piano"
    OstinatoBajo A2 E3 A3
    OstinatoBajo E2 B2 E3
    OstinatoBajo D2 A2 D3
    CadenciaFinal E2 G#2 A2
:|

MotivoDerecha n1 n2 n3 cima |:
    (:) n1
    (:) n2
    (:) n3
    (:) cima
    (:) n3
    (:) n2
    (:) n1
    silencio
:|

OstinatoBajo grave quinta octava |:
    (:) grave
    (:) octava
    (:) quinta
    silencio
    (:) grave
    (:) octava
    (:) quinta
    silencio
:|

CadenciaFinal dominante sensible tonica |:
    (:) dominante
    silencio
    (:) sensible
    silencio
    (:) tonica
    (:) (tonica + 7)
    (:) tonica
    silencio
:|
