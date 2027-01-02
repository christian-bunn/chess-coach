# Chess Coach

A chess trainer for one person, on one computer. It tells you what to practise today, watches how you play, and
aims the practice at what's costing you games:

    play  ->  review  ->  practise what went wrong  ->  learn what's missing  ->  play again

Three rules hold everywhere:

- **The engine decides what's true.** Stockfish does the chess, and the coach only puts it into words. Courses,
  lessons, endgame drills and puzzles are all checked by the engine before they reach you, and a test fails if one
  is edited without being checked again. The few things written by hand (the plan behind an opening move, a
  lesson's advice) say so.
- **It's yours alone.** Everything runs on this computer and listens only to it. No account, no ads, nothing sent
  anywhere. The one exception is bringing in your own games from Chess.com or Lichess, when you ask for it, and
  then only your username goes to that site. (A second copy can be put on a server for someone else, on purpose
  and behind a passcode: see [A copy for someone else](#a-copy-for-someone-else). Yours stays as it is.)
- **Your progress is kept.** It lives in `progress/` as plain files. A change to the app takes old files along
  with it.

![Today's plan](docs/screenshots/home.jpg)

| | | |
|---|---|---|
| ![Picking an opponent](docs/screenshots/play.jpg) | ![An opening course](docs/screenshots/course.jpg) | ![Learning a line](docs/screenshots/line.jpg) |

## Start it

Double-click **Chess Coach.command** in this folder (or run `./start.sh`). The first time, it sets up what it
needs; after that it starts the coach and opens it in your browser at http://127.0.0.1:8000. Closing the
Terminal window stops it. To keep it in the Dock like any other app, open it in Chrome or Safari and choose
*Install* or *Add to Dock*.

It needs three things on the computer first:

```bash
brew install stockfish node python    # macOS. On Ubuntu: sudo apt install stockfish nodejs npm python3-venv
```

Python 3.12 or newer and Node 20 or newer. Stockfish can also be a copy in `./engine/stockfish`, or anywhere
`STOCKFISH_PATH` points.

**The coach's voice (optional).** The coach can read its comments aloud. Without this it uses your browser's own
voice, where there is one.

```bash
cd backend && .venv/bin/python -m piper.download_voices --download-dir ../voices en_US-joe-medium   # about 60 MB
```

## What's in it

### Home

The first page of the day. Four quick questions the first time (how much you've played, what you want most,
minutes a day, days a week) and then every day a plan that fits: what's due for review first, tactics most days,
a real game most days, a little that's new, and more of whatever your games say you need. It stays put for the
day and ticks off as you go; the sidebar shows how far through you are from any page, and says what's next when
you finish something. Beside it: your streak, your week, your last game with a way straight into its review, and
your ratings. Under the plan are the things people open the app for whatever the plan says: today's puzzle (one a
day, the same all day), rated puzzles, a game, the analysis board.

### Play

Thirteen opponents from Pebble (about 400) to Fathom (Stockfish at full strength), close together where it
matters, between 400 and 1600. Each has a style: Biscuit grabs material, Thistle attacks with the queen, Cobbler
trades everything off, Bramble defends. The weaker ones go wrong the way people do, by missing what a move
attacks or leaving a piece loose, and not by playing a random move.

Play always opens the choice of who to play. A game that's still going is at the top of that page (and waits on
Home); the last one that finished is a button away.

Three kinds of game:

- **Coached:** every move graded as you play, comments at the moments that matter, a retry when you slip, hints
  in steps (the idea, the piece, the move) and take-backs. And threat checks: when the bot's move threatens to
  win something or to mate, the coach asks what. Click what's threatened and it says yes and what it is; "Show
  me" shows it. The board stays yours while it asks: touching a piece to see where it goes is never a wrong
  answer, and you can just play your move, which is then graded like any other (the coach corrects a move once
  it's played, not before). It only asks when the engine finds a real threat, and the game counts how many you
  found against how many you had shown to you.
- **Graded:** grades and the evaluation bar, but no help.
- **Unassisted:** a real game. Nothing until it's over.

Graded and unassisted games count towards your playing rating. With or without a clock: twelve to choose from,
or any minutes and seconds you type. Every finished game is kept, with its review and the time each move took.

During a game you can look back through the moves (the board says so, and returns to the game when a move
arrives), take a move back in a coached game, offer a draw (the bot agrees unless the engine has it clearly
ahead), and resign. A move made while the bot is thinking is played the moment it's your turn, if it's still
possible. Afterwards: a rematch with the same colours or swapped.

A game can also start from any position: paste one on the New game page, set one up on the analysis board, or
play on from a puzzle, a course line or a move in a review. The bot moves first if it's its turn. A game from a
set-up position is kept and reviewed like any other, and its mistakes become puzzles like any other's, but one
side may start well ahead, so it never counts towards your rating, your record against the bot, the milestones
or your results.

A bot can also open the way your real opponents do. Turn on "Openings your opponents play" on the New game page,
and in each position it picks its reply from what your opponents played there in the games you've brought in, as
often as they played it, and says so ("3... Nf6: played in 41 of your 100 games that got here"). When your games
run out it says that too, and carries on as itself. Only games against real people count, with you on the same
side, and a position needs two of them. Every opening course has a button that starts such a game from the
course's position, so you practise the answers you really meet.

### Tactics

30,670 puzzles from real games, from very easy to about 2800.

- **Rated puzzles** near your level (or easier, or harder), with a rating that moves in big steps at first and
  then settles. Hints in steps, the solution played out on request, and what the puzzle was about in plain
  words. Misses come back after 1, 4 and 14 days.
- **While you solve:** the arrow keys go back over the moves so far and forward again, so you can see how the
  position came about. When it's over: try it again, open it on the analysis board, or copy the position. A
  wrong try can show the reply that refutes it.
- **Solved** is said in green with a tick at the head of the puzzle, and a wrong try in red, so there's no
  mistaking one for the other. In a puzzle from your own game, the mark of the move you played there (a red cross
  for a missed win) moves down beside that move once the puzzle is over.
- **Puzzles you've done:** every one, newest first, to open again. The dots of a session reopen its puzzles too.
- **Why it works:** when a puzzle is over, every move of the solution says what it does (the fork, the pin, the
  threat, the defender that was drawn away), what happens if your opponent does something else, and what's wrong
  with the move that looks more natural. Choose a move to see it on the board, with the squares it's about marked.
  All of it is the engine's own: a threat is only named if a search finds it, and another move is only called
  worse on the engine's line for it.
- **Themes:** 60 of them (undefended pieces, forks, pins, skewers, back-rank mates and so on), each starting with
  what to look for and an example.
- **Survival:** harder and harder until three misses, with one skip. **Sprint:** as many as you can in three
  minutes. In both, a miss stays on the board until you press Next, with the right move drawn, what was wrong with
  yours and the solution to step through; a Sprint's clock stops while you look. A run is a mix: about one puzzle
  in three is a checkmate (most of the easiest puzzles are, so a run used to be little else), and the others
  change from one to the next. Both end with every puzzle of the run, your accuracy and longest streak, and a
  chart of past runs.
- **Your own mistakes:** positions from your games where you went wrong, each coming back on a schedule (a day,
  3 days, a week, two weeks, a month) until you get it right every time. Each one explains the engine's move the
  same way, and shows that the reply that punished your move in the game doesn't work against it. Each has its
  own address, hints, a link to the game it came from, and the arrows walk back through that game.
- **Calculate first:** a switch on any puzzle. The pieces stay where they are while you enter the whole line,
  your moves and the replies you expect, by tapping or typing squares; each shows as a numbered arrow. Then it's
  checked and played out: a wrong move of yours is a miss as usual, a reply you didn't foresee is shown and you
  carry on from there, and a line seen to the end before anything moved is counted as that.
- **Finish it off:** the last position you were still winning in any game you went on to draw or lose, kept as a
  drill. You play it out against a bot while the engine checks every move: one that lets the win slip is caught
  at once, with the reply that shows why, and can be taken back. Converting it means checkmate, or a decisive lead
  held for five moves. They come back on the same schedule as your mistakes, and turn up in the daily plan.
- **Safe or not?** Moves you played in your own games, drawn as an arrow just before they're played. You say whether
  it's safe or loses something, then see which: the reply that wins something and what it wins, or that the engine
  finds nothing against it and what happens if the piece is taken. Ten to a round, about half of each sort, and the
  ones you get wrong come back. Only clear cases are asked (at least two pawns' worth lost or a quick mate, against
  moves that cost nothing but look risky), and each is checked again with a longer look first.
- **Is there a tactic?** Ten positions from real games. About half hold a tactic and half don't, and nothing on the
  board says which: material is level in all of them. Say whether there's something, then play: the tactic's first
  move, or any sound move where there's nothing. The quiet ones are positions where a real player then went wrong,
  after the engine has confirmed there was nothing to find, and you're told what happened in that game. It never
  touches your tactics rating.

### Learn

- **Fundamentals:** 19 short lessons on what wins and loses games below about 1500: what the pieces are worth,
  whether a piece is safe, checks-captures-threats, the basic tactics, king safety, winning a won game. Mostly
  doing: find the move, tap the squares, answer a question. What a step says is drawn on its board, so nobody has
  to work it out in their head: when the words say a piece attacks, guards or pins something, there's a line from
  that piece to its target, red for the other side's and blue for your own. A question whose answers are moves
  draws each one as an arrow with the answer's number on it, and each answer shows the piece and says the move in
  words ("Knight to f3") beside how it's written. Every line is checked against the board, like the rest of a
  lesson, and none gives an answer away.
- **Opening courses:** twelve short courses of the lines you'll really meet, 10 to 14 lines each, 6 to 9 moves
  deep, with the plan in plain words. For White: the Ponziani, the Italian Game, the Ruy Lopez, the Vienna Game,
  the London System, the Queen's Gambit, and what to do when Black doesn't answer 1.e4 with 1...e5. For Black
  against 1.e4: 1...e5, the Caro-Kann and the Sicilian. Against 1.d4: the Queen's Gambit Declined and the King's
  Indian. They're listed that way, since a full set of openings is one of each kind, and the daily plan leaves the
  choice to you: with no course under way it says to pick one, and doesn't pick for you. You learn a
  line with the moves shown, play it from memory, and it comes back on its own schedule. Step back at any point
  to reread why a move is played; a line you slip on comes round once more before the session ends; a good move
  the course doesn't use isn't held against you; a chapter, or everything you've learned, can be practised whole,
  and a line or a course put back to new. The quick quiz asks ten positions from the lines you've learned, one move
  each and in no order, and shows the move and its plan when you miss one; it's practice, so nothing is
  rescheduled. And the courses follow you into your games: every review says how far the game followed a course,
  who left it and with what, and what the course plays there, with a button to practise that line. Leave a line
  you'd learned in a game you play here, and it comes back the next day.
- **Checkmates:** 14 patterns (back rank, ladder, smothered, Arabian, Anastasia's and the rest): what each looks
  like, then solving it, then finding it in real games.
- **Endgames:** 27 drills from mating with two rooks up to Lucena and Philidor. Each gives the idea and the steps
  to remember, then you play it out against the engine from one of 135 starting positions. A move that lets the
  win or the draw slip is caught at once and can be taken back, and the better move shown. The moves played can
  be stepped through, and your quickest win is kept.
- **Board vision:** eight drills for seeing the board: loose pieces, every check, every capture, knight
  routes, finding a named square, naming a marked one, light or dark, and following a line in your head. Every
  one can be played from the keyboard: type a square (its letter, then its number) instead of tapping it. Scores
  are charted by level. The eighth, Follow the moves, shows a real position and a line of moves to play in your
  head, from two moves up to ten, then asks about the board at the end (where a piece now stands, what was taken
  and where, what's left unguarded) and plays the line out. Eight questions, no clock, and the coach's voice can
  read the moves aloud.
- **Opening explorer:** all 3,865 named openings, to look through, practise and keep in a repertoire, from any
  line you've reached on the board. The name at the top is the position's own and changes as you step. Where a
  course teaches what's on the board, it's there to open. Beside the book moves (the main ones first, the rest on
  request): what happened in your own games from this position, move by move, won, drawn and lost. The line is in
  the address, so it survives a reload and can be linked to.

### Analyse

- **Your games:** everything you play here, and games you bring in from Chess.com, Lichess or a PGN file,
  including games that start from a set-up position. They're graded in the background by a second engine that
  waits whenever you're using the first.
- **The review:** in two parts. The summary comes first: both sides' accuracy side by side, how many moves of
  each grade each side played (a count takes you to the next of them), accuracy in the opening, middlegame and
  endgame, the graph, where the game turned, one thing to work on with a button to practise it, and the moments
  worth trying again. Then move by move (Enter, or any step): the coach's card sits on top and says what the move
  was ("12.Qc1 is a miss") and, in a sentence or two, why: the move you missed by name and what it wins, or the
  reply that punishes yours and the move that was best. Nothing is held back here the way it is while you play.
  Under it are the first few moves of the better line, to point at or tap through; the engine's full lines are
  behind the dots for when you want them. Every move is listed below, and the graph and the step buttons stay in
  view at the bottom. On the board the move's mark is on the piece and its two squares take the mark's colour. A
  move that had a better one has it drawn as a green arrow, and a move of yours that gave something away has the
  reply that shows it in red. Best move (B) plays the engine's move on the board in place of yours, to see where
  it would have led. In a game played on from a line of moves (the end of
  a course line, a move of another game), the moves that were already on the board get their marks too, book
  moves as book: the review grades them the first time it's opened and keeps them with the game, apart from the
  moves you played, so your accuracy is still of those. N and P go to the next and previous mistake, and the
  game plays itself through on request. From any move: analyse
  from here, ask why not another move, play on from here against a bot, or take the game away as PGN.
- **Patterns:** the mistakes that keep coming back across your games, worst first, each with an example. It says
  so when there are too few games to be sure, and doesn't invent a reason for a mistake that has none it can show.
- **Analysis board:** any position, both sides, the engine's lines as you go, each move of them to point at or
  play. How deep it looked, and a longer look on request. What the other side is threatening (X). The book
  moves from here. Variations as a tree: another move from any position starts a new line beside the old one,
  lines sit nested under the move they leave from, and any of them can be moved up, made the main line or
  deleted. Paste a position or a game, with its variations; copy or download the game as PGN, with them; save a
  board to come back to. The whole tree and which way the board faces are in the address. Every "Analyse this"
  in the app opens it on that position.
- **Guess the move:** go through any game in your library, guessing one side's moves before you see them: one of
  your own, or a master's brought in as PGN. The opening plays itself, then each guess is compared with the move
  that was played: the same, as good, better (when the game's move was a slip), a little worse, or clearly worse
  with the reply that shows why. Three points down to none, a best score kept for each game and side, and the
  clearly worse guesses listed at the end to open on the analysis board. A game can be stopped early, and survives
  a reload.
- **Why not…?** On the analysis board, press it (or W) and make the move you're wondering about. Instead of being
  added, it's answered in words: whether it's as good as the engine's choice, a little worse or clearly worse,
  what the reply is and what that does, and what the engine would play, each with its line to step through. Like
  the puzzle explanations, every sentence comes from an engine line or the board.

### Progress

Ratings and accuracy over time, the share of threats you spot, your Survival and Sprint runs, a 12-week calendar, where your time goes, your
strongest and weakest tactic themes once there are enough puzzles to say, what your games say, your results by
colour and opening, and 28 milestones for real improvement (a first win against a 1000-rated bot, a tactics
rating of 1400, a clean game) and not for clicking.

### Settings

What you want most and how long you have, dark or light, four board colours, three sets of pieces (Classic,
Modern and Letters; the last two are drawn for this app), how fast the pieces move, always promoting to a queen,
moves made ahead of time, threat checks, sounds and how loud, the coach's voice, how the coach behaves in a coached game, whether
the next puzzle comes by itself, the evaluation bar, and a copy of all your progress to download.

### On a phone

Every page works on a phone, and is laid out for one. A page opens with its title, big, at the top of the screen,
with the way to Settings in the corner beside it. The tabs float over the foot of the screen, a page scrolls under
them, and a highlight slides to the one that's open. Places to go are a short list on one card (a picture, a name,
a quiet line, what's waiting, an arrow) and not a box each: Learn fits on one screen, and so does the choice of
who to play. Settings are a row each, in groups. On a wider screen the same things are cards side by side, as
before.

On a page with a board, the board stays where it is and the
panel under it scrolls, so what the coach says is read with the position still in view; the board gives up a
little of its size when it has to, so that the panel always has room for a few lines. The title is one row, the
taken pieces share a row, and the button for what to do next stays at the foot of the panel. A page with
something on its board has the whole screen: the tabs make way, and the arrow beside the title goes back to
them. A puzzle is laid out to be solved without scrolling: what's asked and your rating in one
row, the buttons (a move back, a move on, a hint, the next puzzle) always in view, and its settings behind the
cog. A list to choose
from (the openings, your mistakes) has the whole page until something is on the board. On a small phone with the
browser's bars showing there isn't room for both, so the page scrolls as a whole; on its side, the board and the
panel sit next to each other. Pieces move by a tap on the piece and a tap on the square, or by dragging. The page
itself stays put under a finger: only what has more to show scrolls.

On an iPhone, open it in Safari and choose Share, then *Add to Home Screen* (the home page says so once). It then
opens like an app: full screen, clear of the notch and the home bar, with more room for the board.

Some versions of iOS treat an app opened that way oddly: they put a blurred bar of their own over the top, count
the parts of the page under their bars as not showing, and let a page as tall as the screen be dragged up and
down by the difference. The app measures what the phone says (`frontend/src/ui/screen.ts`), and on such a phone
it is held in place: fixed to the screen at its full height, with nothing under it to drag. Where iOS keeps its
word, nothing changes. Opened from its icon, the app also starts a little lower on any iPhone, so that the blur
has only the dark band above the app to work on. The same numbers go with a note of feedback, so a page that
looks wrong on somebody's phone can be explained from here.

The panel under a board stops at its ends and doesn't bounce, so the buttons at its foot stay where they are. A
move named in the text is shown on the board by a tap, and the next tap anywhere puts the board back: on the
board, that tap also does what it would have done, so a piece can be picked up straight away.

### Keys and the mouse

Press **?** on any page for the list. The ones that work on every board:

| | |
|---|---|
| Left, Right | Back and forward through the moves, while you're solving or playing too |
| Up, Down (or Home, End) | The first and the last position |
| F | Turn the board round. It stays turned for that game, puzzle or page, even after the app is closed, until you turn it back |
| Right-click and drag | Draw an arrow (Shift: red, Alt: blue, Ctrl: yellow) |
| Right-click | Circle a square |
| Enter, Space | The page's main button |

Puzzles add H (hint), S (solution) and R (again); the review Enter (go through the game from its summary), N and P (next and previous mistake) and B (the best move in place of the one played); the analysis
board L (engine), X (threat), W (why not a move) and Space (play the best move).

## How moves are graded

Every position is analysed to depth 18 with the top three lines. Scores become a chance of winning from 0 to
100% (the curve Lichess uses), and a move's grade is how much of that chance it gave away:

| Win% lost | Grade |
|---|---|
| 0 (the engine's move) | **Best**, or **Great** if every other move was at least 10% worse |
| under 2 | Excellent |
| under 5 | Good |
| under 10 | Inaccuracy |
| under 20 | Mistake |
| 20 or more | Blunder |

And four special cases: **Book** (opening theory the engine also likes), **Forced** (your only legal move),
**Missed win** (a mate in three or less, or a winning move, passed over for one that only holds), and a retry
offered after mistakes, missed wins and blunders in coached games. The thresholds are at the top of
`backend/app/grading.py`.

## Your files

Everything of yours is in `progress/`, which git ignores:

| File | What |
|---|---|
| `profile.json`, `today.json` | Your answers to the setup questions, and today's plan |
| `activity.jsonl` | One line for everything you finish. The plan, the streak and the charts come from it |
| `puzzles.json` | Positions from your own mistakes, and when each is due |
| `finish.json` | Won positions that got away, and when each is due |
| `tactics.json`, `play.json` | Your tactics and playing ratings, with their histories |
| `courses/`, `repertoire.json` | Course lines and openings you've learned, and when each is due (and which games have been checked against the courses) |
| `lessons.json`, `vision.json`, `endgames.json` | Lessons done, drill levels and bests |
| `games/` | Every game, one file each, with its review |
| `milestones.json` | When each milestone was reached |

A copy of the whole folder is made by itself once a day, when the coach starts, as
`progress/backups/progress-<date>.zip`; the last 14 are kept. Settings has a button for the same zip, to keep on
another disk. To go back to a copy, or move to another computer: close the coach and unzip it over `progress/`.
`COACH_PROGRESS_DIR` keeps the folder somewhere else. (How the app looks and sounds, a half-played game and
saved analysis boards are kept by the browser, not in the folder.)

## A copy for someone else

The coach is for one person, and it keeps one person's progress. For friends to use it from their phones at any
time, a second copy goes on a small server: [deploy/README.md](deploy/README.md) has the steps, written for Oracle
Cloud's free server. That copy is reached over https at its own address and asks for a passcode, made on the
server when it's set up. Until the passcode has been typed, it gives out the page and nothing else. With the
passcode each person types a name, and each name has its own progress: a coach of their own behind the one
address, sharing the engine. A name isn't a password. It keeps a handful of friends' progress apart; it doesn't
keep them out of each other's. Each of them can write you a note from Settings (what went wrong, what they'd
like), and `deploy/feedback.sh` reads the notes and answers them from your own computer.

Nothing about your own copy changes. Without a passcode and a server name in its environment (`COACH_PASSCODE`,
`COACH_HOSTS`), the coach still listens only to this computer, answers only to its own names and asks for
nothing, and it refuses to start with a server name and no passcode.

## Working on it

```bash
./dev.sh          # the backend on :8000 and the page on :5173, reloading as you edit
```

Checks:

```bash
cd backend && .venv/bin/python -m pytest -q        # about 900 tests, a minute or two
cd frontend && npm run typecheck && npm run build
```

Settings, as environment variables or lines in `.env`: `STOCKFISH_PATH`, `COACH_ANALYSIS_DEPTH` (18),
`COACH_ANALYSIS_TIME` (2 seconds, the cap on a slow machine), `COACH_ANALYSIS_LINES` (3), `COACH_ENGINE_THREADS`,
`COACH_ENGINE_HASH_MB` (256), `COACH_VOICE=off`, `COACH_PROGRESS_DIR`.

### Where things are

```
backend/app/
  main.py            Starts the engine, opens your files, serves the API and the built page
  routes/            The API, one module per feature. Each opens its own files in setup(), and offers Home what
                     it needs to know as signals(state)
  engine.py          Stockfish: one process to analyse, one to play
  grading.py facts.py coach.py advice.py guide.py explain.py
                     From the engine's lines to grades, reasons, comments, hints and why a move is played
  bots.py levels.py  The opponents, how they choose moves, and your playing rating
  tactics.py         The puzzle set, choosing the next one, your tactics rating
  puzzles.py         Puzzles from your own mistakes, with spaced repetition
  solution.py why_not.py
                     Why a puzzle's solution works, a move at a time, and what's wrong (or not) with any move
  finish.py          Won positions that weren't won, as drills to play out
  courses.py repertoire.py openings.py
                     Opening courses, your repertoire, and the named openings
  lessons.py vision.py endgames.py
                     Lessons, board-vision drills, endgame drills and checkmate patterns
  imports.py background.py insights.py
                     Bringing games in, grading them in the background, and what they say
  today.py progress.py profile.py activity.py
                     The daily plan, streaks, charts and milestones, and the log they're made from
  storage.py backup.py config.py speech.py
                     Safe reading and writing of your files, and the daily copy of them
backend/data/        Openings, courses (with the seeds they're grown from), tactics, lessons, endgames
backend/tools/       Scripts that make and check that data (below)
frontend/src/
  App.tsx router.tsx state.tsx today.tsx prefs.ts api.ts
                     The shell: sidebar, page addresses, what's shared between pages
  ui/ styles/        The building blocks every page uses, the list of shortcuts, and the colours and type
  board/             The board, the layout of a page with a board, clocks, sounds, grades, and what every page
                     with a line of moves shares: the arrow keys (useMoveKeys), the step buttons, analysis links
  review/            The game review, used by Play and Analyse
  features/<name>/   One folder per page: home, play, tactics, mistakes, finish, learn, courses, lessons,
                     endgames, explorer, analyse, games, progress, settings
start.sh  "Chess Coach.command"   Start the app      dev.sh  Run it for working on it
```

Pages have real addresses after the `#`, so a reload or the back button lands where you were:
`#/tactics/theme/fork?count=10`, `#/learn/courses/ponziani`, `#/analyse/games/<id>?move=24`.

### Changing what it teaches

All of it is data that a script checks with the engine. Run these from `backend/`:

- **Opening courses** are written by hand in `data/courses/seeds/` (each line's moves, with the plan behind them
  in a `.notes.txt` beside it) and made into the courses by `.venv/bin/python tools/grow_course.py [course ...]`.
  It checks every move of yours against the engine, writes why each move is played, and records its verdict on
  each line, so a test fails on a line that hasn't been checked. When a course is rewritten, `--replaces OLD.pgn`
  records which new line carries on from each old one, so nothing you've learned is lost.
- **Lessons:** edit `data/lessons/*.json`, then `.venv/bin/python tools/check_lessons.py [lesson ...]`. It
  confirms every answer and writes a reply for every wrong move. `--make-pool` remakes the board-vision positions.
- **Endgames and checkmates:** edit `data/endgames/*.json`, then `.venv/bin/python tools/check_endgames.py [id ...]`.
- **Tactics:** the set is picked from the [Lichess puzzle database](https://database.lichess.org/#puzzles):
  `zstd -dc lichess_db_puzzle.csv.zst | .venv/bin/python -I tools/build_tactics.py`, and `--check` goes over the
  result.
- **Bots:** `python -m tools.calibrate_bots play --minutes 8` plays them against each other and against
  Stockfish's own rated settings, to see how strong they really are.

## Credits

- [Stockfish](https://stockfishchess.org) does the chess. It's installed separately and isn't part of this
  project.
- Opening names: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), public domain (CC0).
- Tactics puzzles: the [Lichess puzzle database](https://database.lichess.org/#puzzles), public domain (CC0).
- The coach's voice: [Piper](https://github.com/OHF-Voice/piper1-gpl), with the `en_US-joe-medium` voice.
- The board: [react-chessboard](https://github.com/Clariity/react-chessboard) and
  [chess.js](https://github.com/jhlywa/chess.js); on the server, [python-chess](https://python-chess.readthedocs.io).
- Type: Bricolage Grotesque and Figtree, both under the SIL Open Font License, bundled so nothing is fetched.
- The board's sounds in `frontend/public/sounds` are third-party recordings added by the repository owner, and
  carry their own terms rather than this project's.

Claude once wrote the coach's comments from an engine fact sheet. That was removed, because wording made from
the engine's own analysis turned out to be more reliable. The plan for the whole app is in
[docs/PLAN.md](docs/PLAN.md).
