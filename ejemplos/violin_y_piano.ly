\version "2.26.0"
\score {
  \new PianoStaff <<
    \new Staff = "canal1" {
      \clef treble
      \set Staff.midiInstrument = #"violin"
      \absolute {
        a'4 c''4 e''4 a''4 gis''4 e''4 c''4 b'4
        a'4 b'4 c''4 d''4 e''4 c''4 a'4
      }
    }
    \new Staff = "canal2" {
      \clef bass
      \set Staff.midiInstrument = #"acoustic grand"
      \absolute {
        a,4 r4 e4 r4 e,4 r4 b,4 r4
        a,4 r4 e4 r4 e,4 r4 a,4
      }
    }
  >>
  \layout { }
  \midi { \tempo 4 = 104 }
}
