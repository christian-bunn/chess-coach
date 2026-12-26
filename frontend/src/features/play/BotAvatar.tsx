import type { AvatarShape, Bot } from './api'

// Every opponent is a coloured shape with a face. The shape is drawn on a 48-unit square; `at` is where the face sits.
const SHAPES: Record<AvatarShape, { path: string; at: number }> = {
  circle: { path: 'M24 3a21 21 0 1 1 0 42 21 21 0 0 1 0-42z', at: 23 },
  square: { path: 'M11 4h26a7 7 0 0 1 7 7v26a7 7 0 0 1-7 7H11a7 7 0 0 1-7-7V11a7 7 0 0 1 7-7z', at: 23 },
  triangle: { path: 'M20 6.500a4.600 4.600 0 0 1 8 0l17 30.300a4.600 4.600 0 0 1-4 6.900H7a4.600 4.600 0 0 1-4-6.900z', at: 29 },
  diamond: { path: 'M20.800 3.700a4.500 4.500 0 0 1 6.400 0l17.100 17.100a4.500 4.500 0 0 1 0 6.400L27.200 44.300a4.500 4.500 0 0 1-6.400 0L3.700 27.200a4.500 4.500 0 0 1 0-6.400z', at: 23 },
  hexagon: { path: 'M21.500 3.200a5 5 0 0 1 5 0l14.700 8.500a5 5 0 0 1 2.500 4.300v16a5 5 0 0 1-2.500 4.300l-14.700 8.500a5 5 0 0 1-5 0L6.800 36.300A5 5 0 0 1 4.300 32V16a5 5 0 0 1 2.500-4.300z', at: 23 },
  star: { path: 'M21.300 5.200a3 3 0 0 1 5.400 0l4.500 9.200 10.200 1.500a3 3 0 0 1 1.700 5.100l-7.400 7.200 1.800 10.100a3 3 0 0 1-4.400 3.200L24 36.700l-9.100 4.800a3 3 0 0 1-4.400-3.200l1.800-10.100L4.900 21a3 3 0 0 1 1.700-5.100l10.200-1.500z', at: 23 },
  drop: { path: 'M22 4a2.800 2.800 0 0 1 4 0c7.500 7.800 15 16.200 15 24.500a17 17 0 0 1-34 0C7 20.200 14.500 11.800 22 4z', at: 28 },
  shield: { path: 'M22.800 3.500a4 4 0 0 1 2.400 0l15.300 4.900A3.500 3.500 0 0 1 43 11.700V23c0 10.500-7 17.800-17.600 21.600a4 4 0 0 1-2.800 0C12 40.800 5 33.500 5 23V11.700a3.500 3.500 0 0 1 2.500-3.300z', at: 21 },
}

/** `happy` and `sad` are for the end of the game, `thinking` for its move. */
export type Mood = 'calm' | 'happy' | 'sad' | 'thinking'

const MOUTHS: Record<Mood, string> = {
  calm: 'M19.500 0h9',
  happy: 'M18.500-1q5.500 5.500 11 0',
  sad: 'M19 1.500q5-4 10 0',
  thinking: 'M21.500 0h5',
}

export function BotAvatar({ bot, size = 48, mood = 'calm' }: { bot: Pick<Bot, 'avatar'>; size?: number; mood?: Mood }) {
  const { path, at } = SHAPES[bot.avatar.shape] ?? SHAPES.circle
  // Thinking, it looks up and to the side.
  const [dx, dy] = mood === 'thinking' ? [1.300, -1.500] : [0, 0]
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} className={`play-avatar ${mood}`} aria-hidden>
      <path d={path} fill={bot.avatar.colour} />
      <path d={path} className="play-avatar-edge" />
      <g className="play-avatar-eyes">
        {[17.500, 30.500].map((x) => (
          <g key={x}>
            <circle cx={x} cy={at} r="4.300" fill="#fff" />
            <circle cx={x + dx} cy={at + dy} r="2.200" fill="#1b1420" />
          </g>
        ))}
      </g>
      <path d={MOUTHS[mood]} transform={`translate(0 ${at + 9})`} fill="none" stroke="#fff" strokeWidth="2.200" strokeLinecap="round" />
    </svg>
  )
}
