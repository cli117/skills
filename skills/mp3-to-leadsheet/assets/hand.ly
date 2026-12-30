\version "2.24.0"
#(set-global-staff-size 13.6)
\paper {
  paper-width = 98\bp
  paper-height = 81\bp
  left-margin = 6\bp right-margin = 1\bp
  top-margin = 4\bp bottom-margin = 3\bp
  indent = 0
  print-page-number = ##f
  tagline = ##f
  ragged-right = ##f
  ragged-last = ##f
  ragged-bottom = ##t
  ragged-last-bottom = ##t
  page-breaking = #ly:one-page-breaking
  top-system-spacing.basic-distance = #5
}
\layout {
  \context { \Score
    \omit BarNumber
    \omit TimeSignature
    \override SpacingSpanner.strict-note-spacing = ##t
    proportionalNotationDuration = #(if ((object-property 'proportionalNotationDuration 'translation-type?) 1/4)
                                        1/4 (ly:make-moment 1 4))
  }
  \context { \PianoStaff
    \override StaffGrouper.staff-staff-spacing.basic-distance = #10.7
    \override StaffGrouper.staff-staff-spacing.padding = #1.3
  }
}
