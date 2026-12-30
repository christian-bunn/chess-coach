# The plan: one app that makes you a much stronger chess player

## The idea

Most chess apps give you a pile of features and leave you to work out what to do. This one should tell you what
to do today, watch how you play, and aim the practice at what's costing you games:

    play  ->  review  ->  practise what went wrong  ->  learn what's missing  ->  play again

Everything below serves that loop. It runs on this Mac only, for one person, with no account and no ads.

## Rules that don't change

- **The engine decides what's true.** Stockfish does the chess and the coach puts it into words. Text written by
  hand (course notes, lessons) is checked against the engine and marked as written.
- **Local only.** Both servers listen on this computer. The one thing that goes online is importing your own
  games, when you ask for it.
- **Your progress is safe.** Changed file formats are migrated, never dropped. A backup from before this work is in
  `progress/backups/2026-12-26/`.
- **Its own look.** Original design, bots and names, not a copy of another chess site.

## What you'll have

### 1. Home: what to do today
- A short daily plan built from what's due and what you're weak at, for example: 5 due reviews, 10 tactics on
  forks, one course line, one game.
- A day streak, a weekly goal and your ratings over time.
- One button that starts the next thing.
- A first-run setup: your rough level, minutes a day, and what you want to work on.

### 2. Play
- Bots from complete beginner to full Stockfish, each with a name, a style and a rating.
- Low-rated bots that make human mistakes (missing a fork, grabbing a pawn) and not random ones.
- Everything there now: coached, graded and unassisted games, clocks, hints, take-backs, sounds.
- After a game: accuracy, the moments that mattered, and one thing to work on, linked to practice for it.

### 3. Tactics
- Thousands of real-game puzzles, with a rating for you that moves as you solve.
- Practice by theme: forks, pins, skewers, discovered attacks, back rank, mates in 1, 2 and 3, and more.
- **Survival** (keep going until three misses) and **Sprint** (as many as you can in three minutes).
- Your own mistakes keep coming back on a schedule, as they do now.

### 4. Learn
- **Opening courses for beginners**, only the lines you'll actually meet: about 8 to 12 lines each, 6 to 9 moves
  deep, with the plan in plain words.
  - White: Ponziani (cut from 102 lines to the common ones), Italian Game, London System.
  - Black: 1...e5 against 1.e4, and the Queen's Gambit Declined against 1.d4.
- **Endgames**: the ones every player needs, played out against the engine until you can do them cold.
- **Checkmates**: the classic patterns, then finding them in real positions.
- **Fundamentals**: short lessons on principles, piece safety and the basic tactics.
- **Board vision**: quick drills for squares, knight moves and spotting undefended pieces.
- The opening explorer that's there now.

### 5. Analyse
- An analysis board: set up or paste a position or game, see the engine's lines, try moves.
- Import your games from Chess.com, Lichess or a PGN file, analysed in the background.
- Saved games, as now.

### 6. Progress
- Rating charts, accuracy over time, and results by opening and by phase of the game.
- Your weaknesses in order, each with a button to practise it.
- Milestones for real improvement.

## How it's built

**Foundation first, by one author.** Several agents can only work at once if they don't share files, so this step
comes before the rest:
- Backend: `main.py` split into one router per feature (`app/routes/`), with shared engine access and storage.
- An activity log (`progress/activity.jsonl`): every puzzle, game, line and drill adds one record. Home and Progress
  read it, so features don't need to know about each other.
- Frontend: a sidebar shell with real page addresses, one folder per feature (`src/features/<name>/`), and a shared
  design system (colours, cards, buttons, board layout).
- Each feature is registered up front with a placeholder page, router and test file.

**Then the features, in parallel,** each agent owning its own folder, router and tests:

| Stream | Owns |
|---|---|
| Courses | trimmed Ponziani, new beginner courses, course pages |
| Tactics | puzzle set, puzzle rating, themes, Survival, Sprint |
| Endgames and checkmates | drills, positions, playing them out |
| Fundamentals and vision | lessons, board drills |
| Play | bots, human-like mistakes, end-of-game summary |
| Analyse | analysis board, imports, background analysis, weaknesses |
| Home and Progress | daily plan, streak, setup, charts, milestones |

**Then one pass over the whole:** join it up, use every screen in a real browser at desktop and phone size, have
separate agents review it for bugs, fix what they find.

## Done means

- Every section above works in the browser, not just in tests.
- Your existing course progress and puzzles are still there.
- Backend tests, typecheck and production build pass.
- Every repertoire move, endgame result and lesson position is checked by the engine.
- It starts with one command, and the README describes what's there.

## Left out on purpose

- Playing other people, accounts, and anything on the internet beyond importing games.
- Chess variants.
- AI-written commentary on your moves. It was tried before and was less reliable than the engine.

## The review against Lichess and Chess.com (27 December 2026)

Every page was gone through for what someone who trains daily on those sites would miss, and the gaps closed:

- **Every board:** Left/Right step through the moves everywhere, including while solving a puzzle, drilling a
  course line, playing a game, practising an opening or an endgame; Up/Down go to the first and last position;
  F flips; the right mouse button draws arrows and circles; `?` lists the keys. Step buttons under the board do
  the same by touch.
- **Puzzles:** retry, analyse, copy the position, history, puzzle of the day, a difficulty choice, keys for hint
  and solution, results kept for Survival and Sprint. **Your mistakes:** an address each, hints, the game it
  came from, and three bugs (a good move counted as a miss, playing on after mate, any move starting a game).
- **Play:** take back, draw offers, any time control, rematch with the same colours, clocks kept with the game,
  and five bugs that lost a game, a result or the student's place.
- **Review and games:** the comment and the engine's line for the move you're on, next/previous mistake,
  autoplay, play from here, PGN out, more filters and a sort, "get my new games".
- **Learn:** stepping back in courses, lessons, endgames and mate patterns; missed lines once more; chapter
  practice; reset; a naming drill with keyboard entry; one "Continue" on the Learn page.
- **Analysis and explorer:** walkable engine lines, depth, threat, book moves, PGN in and out, saved boards, a
  second line that's kept; the explorer in the address, your own games in it, practice from any line.
- **The app:** a page that fails no longer takes the menu with it; Back returns to where a page was scrolled;
  each page names itself in the tab; daily zip backups of `progress/`.

977 backend tests pass (one skipped, the voice model). Typecheck and production build pass. Each area was tried
in the browser on a copy of the real progress folder, at desktop and phone width.

Then, the same day, what that pass had left:

- **A bot from any position:** a pasted FEN, a board set up on the analysis board, or the end of a puzzle. The
  starting position travels with the game everywhere (the game state, the stored game, the review, the PGN), move
  numbers come from it, and such a game never touches the rating, the bot records, the milestones or the results.
- **Premoves:** a move made while the bot is thinking is played when the turn comes, if it's still legal
  (`onPremove` on the shared board; the queue is in `features/play/index.tsx`).
- **Piece sets:** Classic, Modern and Letters (`board/pieces.tsx`; the last two are drawn there), used by every
  board, small board, row of taken pieces and promotion choice.
- **A variation tree** on the analysis board (`features/analyse/tree.ts`): any number of lines, nested, promoted
  and deleted, in the address and in PGN both ways. Old addresses and saved boards still open.
- Hints are recorded with puzzle results, so the history tells a hint from a miss; the analysis board's flip is
  kept in its address.

And then the three things that had left:

- **Set-up games come in by PGN too:** a FEN header with standard rules (Lichess's "From Position" included) is
  imported, analysed from its position and listed as "From a set position". Chess960 and other variants are
  still left out, and so is a position that can't come up in a game.
- **Mistakes in set-up games become puzzles:** a puzzle carries an optional `fen`, the position its moves start
  from, through saving, attempts, the explanation, hints, the link to its game and playing it out. Puzzles saved
  before have none and behave as they did.
- **The flip is kept with what it was made on** (a game, a puzzle, a lesson step, or the page's address) for as
  long as the window is open, so a reload or coming back finds the board as it was left, and the next puzzle or
  game starts the right way round (`flipKey` on `BoardStage`).

And last, everything that was still on a list anywhere:

- **Set-up games played earlier get their puzzles:** a catch-up (`background.catch_up`) makes puzzles from the
  clearest mistakes of any set-up game played here that has none, once per game, leaving existing puzzles and
  removed ones alone.
- **Lichess from-position games by username:** checked against the live site with the app's own import. Lichess
  files such a game under its speed, so the usual request returns it, and it comes in with its position.
- **The flip is kept in the browser** (the latest 60 flipped boards), so it's still there after the app is
  closed.
- **"Solved today"** counts first tries only.
- **Two routes nothing called** are gone (`POST /api/games`, `POST /api/bots/start`). `GET /api/health` stays:
  `start.sh` asks it whether the app is up.
- **Every board-vision drill takes the keyboard:** a square is typed (its letter, then its number) instead of
  tapped, and a move as two squares.
- **All eleven bots measured at their own skills:** 1,869 games (`tools/calibrate_bots.py`). Each came out in the
  right order and within about 80 points of the rating it shows (the figures are beside `BOTS` in `app/bots.py`),
  so nothing needed changing.

Tried by hand in the browser at the end, on a copy of the real progress folder: a whole coached game from a set-up
position (kept, reviewed from its own first position, its blunder saved as a puzzle as it happened, and that puzzle
played out), promoting and deleting lines on the tree, a game with variations pasted in and copied out, two tabs
on one game, "Get my new games" against the live site, typing squares in a vision drill, and the flip through a
reload.

1022 backend tests pass (one skipped, the voice model). Typecheck and production build pass.

## Five ways to train that the big sites don't have (27 December 2026)

Asked for by the owner once the rest was done. Each is engine-grounded like everything else.

- **Threat checks** in coached games (`advice.whats_threatened`, `POST /api/threat-check`, `threatCheck` in
  `useCoachGame`): after a bot move that leaves a real threat, the coach asks what it threatens. A click on what's
  threatened answers it; any other touch is just the student looking at a piece, and nothing is said (at first the
  board waited for the answer and a wrong click was corrected, which told people off for looking at their own
  moves). They can play on without answering, and the move is graded as always. Only real threats (the null-move
  search, material or a mate within three), never the same one twice, a premove dropped. The tally of those
  found or shown goes with the finished game and is charted on Progress.
- **Where you left your course** (`courses.parting`, `POST /api/courses/check`, `review/YourOpening.tsx`): every
  review says how far the game followed a course, who left and with what, and what the course plays, by position
  so a transposition isn't leaving. A learned line left in a game played here comes back the next day, once per
  game (`progress/courses/games-looked-at.json`).
- **Finish it off** (`finish.py`, `routes/finish.py`, `features/finish`, `progress/finish.json`): the last won
  position (80% or better) of any game drawn or lost, coached ones included, played out against a bot with the
  engine judging each move. A slip is 60% or less. Converted is checkmate, or 95% held for five moves; from 90%
  or more only checkmate counts. Forty moves. The mistake puzzles' schedule, and a task in the daily plan.
- **Calculate first** (`features/tactics/entered.ts`, `Calculate.tsx`, the `playing` status in `usePuzzle`): a
  switch on any puzzle. The line is entered as numbered arrows on an unmoving board, then checked against the
  puzzle and played out. The result is decided by the student's own moves exactly as before; a line of two or more
  moves seen to the end is recorded as calculated.
- **Why not…?** (`why_not.py`, `POST /api/analyse/why-not`, `features/analyse/WhyNot.tsx`): any move on the
  analysis board answered in words from the engine's line for it and the board: as good, a little worse (5 to 10
  points of winning chances), clearly worse (10 or more, or a mate allowed), with the reply, what it costs, and
  what the engine would play. Opened from the review too.

1116 backend tests pass (one skipped, the voice model). Typecheck and production build pass. Each was tried in the
browser on a copy of the real progress folder: a threat check answered wrong and then right, the course note on
the owner's own game, two imported games turned into drills and a slip caught, a three-move line typed and
credited, and a question asked on the analysis board.

## Five more, and two changes to runs (27 December 2026)

Asked for by the owner the same day. Built by five agents in parallel, each in its own files, then wired, tried in
the browser on a copy of the progress folder with fifty real games brought in, and fixed where that showed something.

- **Safe or not?** (`safe.py`, `routes/safe.py`, `features/safe`, `progress/safe.json`, activity kind `safe`): moves
  from the student's own games, judged before they're played. Unsafe: 10 points of winning chances and two pawns'
  worth net, or a mate within three. Safe: under 2 points, nothing lost, and risky to look at. The first 8 plies,
  book moves, forced moves and recaptures are left out of both sorts; each is checked at depth 22 before it's asked.
- **Is there a tactic?** (`spot.py`, `routes/spot.py`, `features/spot`, `progress/spot.json`, kind `spot`): puzzles,
  and the positions before other puzzles' mistakes, seen from the side about to go wrong. Both sorts only with level
  material, nobody in check and five legal moves, because material alone gave the sort away. Quiet means the three
  best moves within 5 points, 30 to 70%, no mate, and nothing won within ten half-moves. The page is sent nothing
  that says which sort a position is until it's answered.
- **Follow the moves** (`vision.py`, `features/lessons/useLine.ts`): an eighth vision drill. Lines are stretches of
  puzzle lines, 2 plies at level 1 to 8-10 at level 5; eight questions, no clock.
- **Guess the move** (`guess.py`, `routes/guess.py`, `features/guess`, `progress/guess.json`, kind `guess`): one
  comparison a guess with `why_not`'s thresholds; 3, 2, 1, 0 points. Imported games now keep the name on the
  student's side (`player`), so a master game shows both names.
- **Openings your opponents play** (`faced.py`, `OwnGames.at(among=)`, `faced` on `/api/bot-move`, the switch in
  `play/Setup.tsx`, `?faced=1`): the bot's reply drawn from the brought-in games in proportion, two games at least.
- **Runs**: a miss waits for Next in Survival and in Sprint, whose clock stops meanwhile (`paused`, `pausedAt` in the
  kept run). A run is mixed by kind (`tactics.run_kind`): one puzzle in three a checkmate, the others varied.
- Found on the way: `facts._material_loss` could name the wrong piece after a run of captures on one square
  ("puts your queen on d4" of a bishop's move), in the coach's comments and reviews. Fixed.

The new drills can be the day's thing to learn in the plan (`safe_ready`, `spot_ready`), and Progress counts them.
A puzzle used in Is there a tactic is passed over by the tactics trainer afterwards (`TacticsStore.met_elsewhere`).

1251 backend tests pass (one skipped, the voice model). Typecheck and production build pass. With this many tests
that use the real engine, three groups side by side starve its time-capped searches and two older tests fail
(`test_threat_check`, `test_no_opening_leaves_a_bot_badly_off`); run the suite in one go, or in two groups at most.
Tried by hand: a whole round of Is there a tactic (every answer path) and of Safe or not, Follow the moves at
levels 1 and 5 and at phone width, a game guessed, stopped and reloaded, a game against a bot opening as the
imported opponents did, and a Sprint miss stopping and restarting the clock.

## The review in two parts (28 December 2026)

Asked for: the marks on the pieces in the review as in a graded game, and a review laid out like Chess.com's.
The mark was already drawn when stepping, but not when jumping to a mistake (that showed the position before the
move, with two arrows), and the comment and the step buttons were far down one long scrolling panel.

- **Two tabs** (`review/GameReview.tsx`). **Summary** (`review/Summary.tsx`): result, both sides in one table
  (accuracy, a count of every grade, accuracy by phase), the graph, the turning point and the one thing to work on
  (`Story.tsx`), the opening, key moments, export, and "Go through the game" fixed at the foot (Enter). A count is
  a button: the next move of that grade by that side. **Move by move**: the coach's card on top
  (`review/Coach.tsx`), the moves in the middle, a short graph and the step buttons at the foot, all in view. Any
  step, by key, button, graph or list, opens it. A review opened at a move (`?at=`, `?move=`) starts there.
- **The coach's card**: mark, move, grade, whose it was, the evaluation; the comment and the engine's lines, which
  scroll if they're long while the buttons stay put (Try again on the student's own graded-down moves, Best move,
  Next). Analyse from here, play from here and why not another move are behind the dots. A move with no comment
  (most of the opponent's) gets a plain line from its grade alone. Trying a move again happens in the same card.
- **The board**: the mark is on the moved piece at every step, and the move's two squares take its colour
  (`Board` `moveColour`, `gradeTint`). Jumping to a mistake now shows the position after it, marked, with the
  better move as an arrow; `previewMove` lost its position-before mode.
- **The report** gained `opponent_phases` (`insights.game_report`), so `REPORT_VERSION` is 2 and stored reports
  are worked out again from the games when the app starts. Nothing kept is lost: reports are derived.
- On a phone the card is under the board with the step buttons, and the start button comes after the numbers.
  The "Guess the moves" button beside a game's title is a picture alone there, which gives the title its room back.
- Left out on purpose: an estimated rating for the game. Nothing the engine measures says what it should be.
- **The moves a game began with.** A game played on from a line of moves (a course line's end, "Play from here")
  starts with moves nobody graded, so its review showed them with no mark: the opening of a game from the Ponziani
  course had no book symbols. The review now grades them itself the first time (`review/useLead.ts`, one
  `/api/grade` a move, about 2 seconds each, the marks arriving as they're done) and hands them to
  `POST /api/games/{id}/given`, which keeps each beside its move as `given` (`GameLibrary.keep_given`), never as
  `grade`. So nothing that counts a game's moves counts them (the report, accuracy, mistakes into puzzles are what
  they were), and the next look is instant. In the review they're marked and counted in the table of grades, said
  to be from "before the game began", and left out of accuracy, key moments and trying again
  (`sideGrades(review, mine, given)`). The review straight after a game does the same without keeping them.

## What the coach says in the review (28 December 2026)

Said of the two-part review: it "throws gibberish at the user", a bad experience for someone learning, and on a
miss it should just show the best move. A recording of Chess.com's review came with it: one headline ("Nf6 is a
mistake"), one plain sentence, an arrow on the board, and Retry, Show, Best and Next.

What was wrong: the review showed the comments written for live play, which keep the answer back on purpose (a miss
said only "There was a much stronger move here", an opponent's mistake ended "Can you find the best move? It's a
capture."), and under every move it printed two of the engine's lines, eight moves each.

- **Looking back** (`coach.look_back`): a second wording of every grade for when the game is over. A miss names
  the move and what it would have done ("You missed 12.O-O-O, which wins a pawn. Now the game is about level."),
  a mistake says what the reply does and what was best, an opponent's bad move says what it gave away and asks
  nothing. It has no grade at the front (the card shows it) and no exclamation marks. It's all from the grade as
  kept, so nothing is asked of the engine. `MoveGrade.looking_back` is set wherever a move is graded
  (`/api/grade`, which takes `theirs` for an opponent's move, `/api/bot-move`, the background review), and
  `GET /api/games/{id}` puts every kept grade into words again as it's sent (`background.looked_back_on`), so
  games from before have it and no file is rewritten. `message` is unchanged and is still what's shown while a
  move is being tried again, where the answer has to stay hidden.
- **One sentence was wrong sometimes**: "Your opponent can answer X and gets the better position" was said of any
  move that lost ground, even one that left the student ahead. It's now "After X" and how things really stand by
  the engine's number (`coach._left_with`): still winning but by less, about level, your opponent is better.
- **The card** (`review/Coach.tsx`): "12.Qc1 is a miss", whose it was, the evaluation; the sentence; and for a
  move of the student's the start of the better line, as far as the move that wins what there is to win
  (`shortLine`), written as lines usually are ("12.O-O-O d6 13.Bxc5", `MoveRefText line`). The engine's two full
  lines moved behind the dots with the other things to do.
- **The board** (`previewMove`): a move that was graded down always has the better one as a green arrow, and a
  move of the student's that gave something away (not a miss) has the engine's reply in red. Best move (B) no
  longer toggles an arrow: it plays the engine's move in place of the one played, with the best-move mark on it
  (`previewBest`), which is the only clear way to show castling or a move to a square the played piece now
  stands on. The card then speaks of that move, "in place of" the other.
- Left alone: the key moments on the summary keep the comment that holds the answer back, since Try again sits
  right under each.

## Openings for someone else, on an iPhone (29 December 2026)

Asked for a friend who wants the app for openings, on his phone: make the openings parts the best they can be, and
the whole app iPhone friendly. (Where it runs for him is a separate question, and not decided here.)

**The phone.** The app already narrowed to one column, but on a real iPhone the board filled the screen and the
panel started below it: in Safari, 22 pixels of the coach's words were in view while a line was being learned.

- **The board stays, the panel scrolls** (`styles/board.css`, under 760 wide). The page is as tall as the screen
  and never scrolls itself; the panel under the board does. The board's size is what's left after the tabs, the
  title, the rows above and below it and `--panel-min` (132 pixels, 96 in a game on the clock), so the panel always
  shows a few lines. The app's own top bar isn't shown on a page with a board (`.shell:has(.stage)`); the page's
  title is one row with only the back arrow; the two rows of taken pieces share one under the board, or sit in the
  clocks' rows. Inside the panel nothing scrolls on its own and every part is as tall as its content.
- **`idle`** on `BoardStage`: a list or a start button with nothing on the board yet (the openings list, your
  mistakes, the start of a run) has the whole page on a phone.
- **Short and sideways.** Under 620 high (a small phone with Safari's bars) there's no room to keep both in view,
  so the page scrolls as it used to with the board at full width. On its side, the board is as tall as the screen
  and the panel is beside it.
- **An iPhone's own habits**: `viewport-fit=cover` and the safe-area insets (top, sides, under the tabs), a dark
  strip behind the clock when it's opened from the Home Screen, no zoom on tapping a text box (16px at least), no
  double-tap zoom or grey flash on buttons, no rubber-banding of the page, and a move's name in a sentence stays
  the height of the sentence. The home page says once, in Safari on an iPhone, how to add it to the Home Screen.
- **The button for what's next stays in view** in a course line and a lesson (the foot of the panel), and the
  "that's done" notice goes over the top of the board, where it doesn't cover it.

**The openings.**

- **Twelve courses, where there were six.** The Queen's Gambit, the Vienna Game and the Ruy Lopez for White; the
  Caro-Kann, the Sicilian and the King's Indian for Black. Made the same way as the first six: a seed and its
  notes written by hand, every move checked and explained by `tools/grow_course.py`, the claims the notes make
  about other moves checked too.
- **Which opening is the student's choice.** The list of courses is in three groups (White, against 1.e4, against
  1.d4), says that a full set is one of each, and marks one in each group as a good first one. It no longer says
  "Start here". With no course part-way through, the daily plan's task is "Pick an opening to learn" (or "your next
  opening") and opens the list; a first line of any course ticks it off (`NewLine.start`, `today._matches`).
- **Quick quiz** (`courses/Quiz.tsx`, `?quiz`): ten positions from the lines learned, in no order and from as many
  lines as there are, each asked once however many lines pass through it, and never the opening's own first moves.
  One try: right plays the move and says why, wrong draws it. At the end, the ones missed and a button to play
  their lines. Nothing is recorded, so no line's schedule moves.
- **Practise all** on a course: every learned line from memory, due or not, as a chapter could be already.
- **The explorer** shows the position's own name as its title, the six main book moves first, and a link to any
  course that teaches what's on the board (its position reached, or these moves on the way to it).

Checked: 1,278 backend tests pass (one skipped, the optional voice), with the typecheck and the production build.
Tried in the browser at 390 by 664 (an iPhone in Safari), 375 by 553, 844 by 390 and desktop size, on a copy of the
progress folder and on an empty one: the setup questions, a line learned and played from memory by tapping, a
Black course, the quiz, the explorer, a game on the clock, a review, a puzzle, a lesson. Not tried on a real
iPhone: the notch and home-bar insets and opening from the Home Screen can't be imitated in a desktop browser.

## A copy on a server, for one friend (29 December 2026)

Asked: how the friend can use it from his phone whenever, without it running on this Mac (a laptop, which sleeps),
and for nothing. Chosen: Oracle Cloud's Always Free server. Until now the app refused anything that wasn't this
computer, on purpose, and "playing other people, accounts, and anything on the internet" was left out. This doesn't
change that for the copy on this computer. It adds a second way to run it, which has to be asked for.

- **The passcode** (`app/access.py`). With `COACH_PASSCODE` set, every `/api/` address but four (whether a
  passcode is needed, signing in, signing out, the health check) answers 401 without a signed cookie. The page
  itself is still given out: it's the code that's public anyway, and it's what shows the box to type in. The cookie
  can't be read by scripts, goes only over https, lasts 90 days and is renewed in use; it holds only when it ends
  and a signature made with a key from the passcode, so nothing is kept on the server and a new passcode signs
  everyone out. Eight wrong tries from one address in 15 minutes, or sixty from anywhere, and the sign-in answers
  429 without looking at what it's given. `COACH_HOSTS` adds the server's name to the names the coach answers to
  and to the pages that may ask it things. A name without a passcode stops the coach from starting, and a passcode
  under 12 characters does too. On a server the list of everything it can be asked (/docs) is off.
- **The page** (`ui/Gate.tsx`): asks `/api/access` before anything is drawn, and shows the box if a passcode is
  wanted. Any request answered 401 later (the sign-in ran out) brings the box back. Settings has Sign out, only
  on such a copy.
- **The server** (`Dockerfile`, `deploy/`): one image with the built page, the backend and Debian's Stockfish,
  run as its own user with the progress in a volume; Caddy in front for https, the only thing that can reach the
  coach's port; `setup.sh` to install Docker, open the server's own firewall as Oracle's documentation says to,
  make the passcode (twenty letters and digits, about 100 bits) and start it; `copy-progress.sh` to bring the
  progress back to this computer, since Oracle may take back a free server it counts as idle. No voice model on the
  server: the browser reads aloud itself.
- **Names** (`app/people.py`), asked for next: "you are prompted to put in your user name and then it takes you
  to your kind of account that has your progress", and it doesn't matter that someone could open someone else's,
  because it's a handful of people who know each other. So a server copy takes a name with the passcode. Each name
  has a folder under `progress/people/` and a coach of its own in front of it: a second FastAPI app with every
  feature's routes, made the first time that person signs in (`main.coach_for`), its files opened by the same code
  that opens the one person's on a computer of their own (`main.progress_open`). The features know nothing of it.
  The cookie's signature covers the name, the passcode check marks each request with it, and the innermost
  middleware (`ToTheirOwn`) hands the request to that person's coach. They share the engine, which takes one
  question at a time, and each has their own background reviewer, which starts its engine only while it has games
  to grade. A name is 2 to 20 letters or numbers and becomes a folder name of small letters, digits and hyphens,
  so it can't point anywhere else. A name nobody has used is asked about first; twelve people at most. On a server
  copy the top-level app has no routes of its own but the health check and the sign-in. What the browser keeps
  for one person (a half-played game, saved boards) is cleared when another name signs in on it.

Checked: the passcode's and the names' tests, and all the others, pass (1,295). The sign-in was used in the browser
on a copy started with a passcode: wrong, right, sign out; then two names, each with their own progress, a mistyped
name asked about, and one person's half-played game gone when the other signed in. The image was built on this
computer (the same kind of processor as the free server) and run behind Caddy: https, the headers, 401 before the
passcode, the Secure cookie, guessing stopped at the ninth try, a move graded by the engine inside it. That was
before names were added; the image wasn't built again after, because Docker stopped answering on this computer.
Not done here, because only the owner of the account can: making the Oracle server, and a real certificate for a
real address.

## Where it stands (26 December 2026)

All of it is built, on the `full-app` branch. Checked at the end:

- 905 backend tests pass (one skipped: it needs the optional voice model). Typecheck and production build pass.
- Every page was opened in the browser on the production build, at desktop and phone size, with no errors and
  nothing running off the side. The launcher starts it from a double-click.
- On a copy of the real `progress/` folder, all 11 mistake puzzles and both learned Ponziani lines were still
  there, the lines now in the new, shorter course.
- Three independent reviews (backend, frontend, how the features talk to each other) were done and their
  findings fixed.

The small things that were known and left then have all been done since (see above): the "solved today" count,
the unmeasured bots, keyboard answers for every vision drill, and the routes nothing called.
