\version "2.26.0"
\score {
  \new PianoStaff <<
    \new Staff = "canal1" {
      \clef treble
      \set Staff.midiInstrument = #"acoustic grand"
      \absolute {
        e'4 e'4 f'4 g'4 g'4 f'4 e'4 d'4
        c'4 c'4 d'4 e'4 e'4 d'4 d'4
      }
    }
    \new Staff = "canal2" {
      \clef bass
      \set Staff.midiInstrument = #"acoustic bass"
      \absolute {
        c4 r4 g4 r4 c4 r4 g4 r4
        g,4 r4 d4 r4 c4 r4 g4
      }
    }
  >>
  \layout { }
  \midi { \tempo 4 = 110 }
}
