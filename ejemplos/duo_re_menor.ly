\version "2.26.0"
\score {
  \new PianoStaff <<
    \new Staff = "canal1" {
      \clef treble
      \set Staff.midiInstrument = #"violin"
      \absolute {
        d'4 f'4 a'4 ais'4 a'4 g'4 f'4 e'4
        r4 f'4 g'4 a'4 cis''4 d''4 a'4 d''4
      }
    }
    \new Staff = "canal2" {
      \clef bass
      \set Staff.midiInstrument = #"cello"
      \absolute {
        d4 r4 a,4 r4 ais,4 r4 f,4 r4
        g,4 r4 d,4 r4 a,4 r4 d,4
      }
    }
  >>
  \layout { }
  \midi { \tempo 4 = 108 }
}
