\version "2.24.0"
#(set-default-paper-size "a4")
#(set-global-staff-size 16.9)
#(define (bar-length n d)
   (if ((object-property 'measureLength 'translation-type?) 1)
       (/ n d) (ly:make-moment n d)))
#(define teal (rgb-color 0.04 0.32 0.34))
#(define muted (rgb-color 0.24 0.36 0.38))
\header { tagline = ##f title = ##f }
\paper {
  oddHeaderMarkup = \markup \column {
    \fill-line {
      \with-color #teal \override #'(font-name . "@HEADING@") \fontsize #@SIZE@ @TITLE@
      \with-color #muted \override #'(font-name . "@BODY@") \fontsize #-0.5 @LABEL@
    }
    \vspace #0.65
    \with-color #teal \draw-hline
    \vspace #0.8
  }
  evenHeaderMarkup = \oddHeaderMarkup
  oddFooterMarkup = \markup \column {
    \vspace #0.9
    \with-color #muted \draw-hline
    \vspace #0.55
    \fill-line {
      \with-color #muted \override #'(font-name . "@BODY@") \fontsize #-1.5 @FOOT@
      \with-color #teal \bold \fromproperty #'page:page-number-string
    }
  }
  evenFooterMarkup = \oddFooterMarkup
  indent = 0
  left-margin = 16\mm
  right-margin = 16\mm
  top-margin = 12\mm
  bottom-margin = 12\mm
  print-page-number = ##t
  print-first-page-number = ##t
  ragged-bottom = ##f
  ragged-last-bottom = ##t
  ragged-last = ##f
  score-system-spacing.basic-distance = #14
  system-system-spacing = #'((basic-distance . 14) (minimum-distance . 10) (padding . 2.35) (stretchability . 30))
  top-system-spacing = #'((basic-distance . 7) (minimum-distance . 5) (padding . 1) (stretchability . 0))
  last-bottom-spacing = #'((basic-distance . 6) (minimum-distance . 4) (padding . 1) (stretchability . 0))
}
sect = #(define-music-function (s) (string?)
  #{ \mark \markup \with-color #teal \override #'(font-name . "@HEADING@") \fontsize #-1 #s #})
voiceNotes = {
  \clef treble
  \accidentalStyle modern
  \set Score.barNumberVisibility = #all-bar-numbers-visible
  \override Score.BarNumber.break-visibility = #end-of-line-invisible
  \override Score.BarNumber.font-name = "@TEXT@"
  \override Score.BarNumber.font-size = #-2
  \override Score.BarNumber.color = #muted
  \override Score.BarNumber.padding = #0.9
  \override Score.RehearsalMark.self-alignment-X = #LEFT
  \override Score.RehearsalMark.padding = #1
  \override MultiMeasureRest.expand-limit = #1
  \override MultiMeasureRestText.font-size = #-1
  \override MultiMeasureRestText.padding = #0.6
  \override Staff.StaffSymbol.thickness = #0.88
  \override Staff.TimeSignature.style = #'numbered
  \override Staff.BarLine.hair-thickness = #1.1
  \override Score.SpacingSpanner.common-shortest-duration = #(ly:make-moment 1/8)
  \override Score.SpacingSpanner.shortest-duration-space = #2.2
  \override Score.SpacingSpanner.uniform-stretching = ##t
  \override Slur.height-limit = #1.9
  \override Slur.thickness = #1.15
  \override Tie.thickness = #1.15
  \autoLineBreaksOff
@VOCAL@
}
verseText = \lyricmode {
@LYRICS@
}
harmony = \chordmode {
@HARMONY@
}
pianoRight = {
  \clef treble \accidentalStyle piano
@RIGHT@
}
pianoLeft = {
  \clef bass \accidentalStyle piano
@LEFT@
}
\score {
 <<
  \new ChordNames \with {
    \override ChordName.font-name = "@CHORD@"
    \override ChordName.font-size = #0.1
    \override ChordName.color = #(rgb-color 0.065 0.215 0.25)
    \override ChordName.self-alignment-X = #LEFT
    \override ChordName.extra-spacing-width = #'(-0.5 . 0.5)
    \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.padding = #0.65
    \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.minimum-distance = #3.7
  } { \harmony }
  \new Staff << \new Voice = "vocal" { \voiceNotes } >>
  \new Lyrics \with {
    \override LyricText.font-name = "@TEXT@"
    \override LyricText.font-size = #0.5
    \override LyricText.self-alignment-X = #CENTER
    \override LyricSpace.minimum-distance = #1.18
    \override LyricHyphen.minimum-distance = #1.0
    \override LyricHyphen.minimum-length = #0.5
    \override LyricHyphen.length = #0.74
    \override LyricHyphen.dash-period = #35
    \override LyricHyphen.padding = #0.14
    \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.minimum-distance = #4.1
    \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.padding = #0.9
    \override VerticalAxisGroup.nonstaff-unrelatedstaff-spacing.padding = #1.7
    \override VerticalAxisGroup.nonstaff-unrelatedstaff-spacing.minimum-distance = #5.2
  } { \verseText }
  \new PianoStaff \with {
    \override StaffGrouper.staff-staff-spacing.basic-distance = #10
    \override StaffGrouper.staff-staff-spacing.minimum-distance = #9
    \override StaffGrouper.staff-staff-spacing.padding = #1.5
    \override StaffGrouper.staff-staff-spacing.stretchability = #1
  } <<
    \new Staff { \pianoRight }
    \new Staff { \pianoLeft }
  >>
 >>
 \layout {
    \context { \Score
      \override StaffGrouper.staffgroup-staff-spacing.basic-distance = #14
      \override StaffGrouper.staffgroup-staff-spacing.minimum-distance = #13
      \override StaffGrouper.staffgroup-staff-spacing.stretchability = #1
      \override StaffGrouper.staff-staff-spacing.basic-distance = #14
      \override StaffGrouper.staff-staff-spacing.minimum-distance = #13.4
      \override StaffGrouper.staff-staff-spacing.stretchability = #1
    }
  }
}
