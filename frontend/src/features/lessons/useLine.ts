import { useEffect, useMemo, useState } from 'react'
import { gameFrom, squaresOf } from '../../board/game'
import { speak, stopSpeaking } from '../play/voice'
import type { VisionQuestion } from './api'

/** Before the first move of a line, and then between one and the next (ms). */
const BEFORE = 700
const BETWEEN = 850

const START = { at: 0, seen: false, playing: true, glide: false }

/** The line of a "Follow the moves" question, played out on the board once it's been answered (`on`). It plays by itself
 * to the end; stepping through it takes over. Until then, and in the drills without a line, nothing moves. */
export function useLine(question: VisionQuestion | undefined, on: boolean) {
  const [state, setState] = useState(START)
  const line = question?.line ?? []
  const of = line.length
  // Back to the start for the next question.
  useEffect(() => {
    if (!on) setState(START)
  }, [on])
  const { at, seen, playing, glide } = on ? state : START

  useEffect(() => {
    if (!on || !playing || at >= of) return
    const timer = window.setTimeout(
      () => setState({ at: at + 1, seen: at + 1 >= of, playing: at + 1 < of, glide: true }),
      at === 0 ? BEFORE : BETWEEN,
    )
    return () => window.clearTimeout(timer)
  }, [on, playing, at, of])

  const step = (to: number) => {
    if (!on) return
    const next = Math.max(0, Math.min(of, to))
    // Only a step forward is a move being made, with its glide and its sound.
    setState((was) => ({ at: next, seen: was.seen || next >= of, playing: false, glide: next === was.at + 1 }))
  }
  const game = useMemo(() => (question?.fen && of > 0 ? gameFrom(line.slice(0, at), question.fen) : null), [question, at])
  return {
    game,
    at,
    of,
    /** The line has been on the board to its end, so the student can go on. */
    seen,
    atEnd: on && of > 0 && at >= of,
    glide,
    lastMove: at > 0 ? squaresOf(line[at - 1]) : null,
    step,
  }
}

/** A line's moves for the coach's voice, each with a number. It says "pawn to e5" for a numbered move, but takes "e5" on
 * its own for the name of a square. The numbers themselves aren't read. */
export const toRead = (notation: string[]) => notation.map((move) => (/^\d/.test(move) ? move : `1...${move}`)).join(' ')

/** Reads a line of moves aloud when it comes up. Null: nothing to read, and anything being read stops. */
export function useReadAloud(text: string | null) {
  useEffect(() => {
    if (!text) return
    speak(text)
    return stopSpeaking
  }, [text])
  return () => {
    if (!text) return
    stopSpeaking()
    speak(text)
  }
}
