### Ejemplo completo Actividad 2: Dúo en Re menor (Violín + Cello) ###

Main |:
    tempo 108

    ### Voz 1: Violín en clave de Sol (16 tiempos: 15 notas + 1 silencio) ###
    canal 1
    clave "sol"
    instrumento "violin"
    (:) {D4 F4 A4 Bb4 A4 G4 F4 E4}
    silencio
    (:) {F4 G4 A4 C#5 D5 A4 D5}

    ### Voz 2: Cello en clave de Fa (16 tiempos: 8 notas + 8 silencios) ###
    canal 2
    clave "fa"
    instrumento "cello"
    Acomp D3 A2
    Acomp Bb2 F2
    Acomp G2 D2
    Acomp A2 D2
:|

Acomp nota1 nota2 |:
    (:) nota1
    silencio
    (:) nota2
    silencio
:|
