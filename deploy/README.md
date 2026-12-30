# A copy of the coach on a server

Chess Coach is made to run on your own computer, for you. This folder puts **a second copy** on a small server, so
that a friend, or a handful of friends, can use it from their phones at any time. Each of them has their own
progress there, and nothing of yours is on it.

It's written for Oracle Cloud's Always Free server, which costs nothing. Any Linux server with Docker would do.

What the copy has that yours doesn't:

- **https**, from [Caddy](https://caddyserver.com), which gets and renews the certificate by itself;
- **a passcode**, made on the server when it's set up. Until it has been typed, the server gives out the page itself
  and nothing else: no games, no progress, no engine. A browser that has typed it is remembered for 90 days from
  when it last used the coach. After eight wrong tries from one place, the sign-in stops answering for 15 minutes;
- **names.** With the passcode, each person types a name, and the name is which progress is theirs. The first time
  a name is used the coach asks before starting someone new, so a slip of the keyboard doesn't. There's room for
  twelve people. A name is not a password: see [What it does and doesn't protect](#what-it-does-and-doesnt-protect);
- **feedback.** Under Settings (and from a line on Home), each person can write a note to you: what went wrong, or
  what they'd like. You read the notes and answer them from your own computer: see
  [What they've written to you](#what-theyve-written-to-you);
- nothing else open: the coach's own port can't be reached from outside, and it doesn't list what it can be asked.

The rules are in `backend/app/access.py` and `backend/app/people.py`, and tested in `backend/tests/test_access.py`
and `test_people.py`. Feedback is `backend/app/feedback.py`.

## Before you start

- **An Oracle Cloud account.** Signing up asks for a mobile number and a credit card, to know who you are. Oracle's
  documentation says the card "will not be charged unless you upgrade your account"; it's authorised for about 1 US
  dollar when you sign up, and that's reversed.
- **This code on GitHub.** The server gets the code with `git clone`, so what you want it to run has to be pushed.
- About half an hour.

## 1. Make the server

**The network first.** In Oracle's console: **Networking**, **Virtual Cloud Networks**, **Actions**, **Start VCN
Wizard**, **Create VCN with Internet Connectivity**. Give it a name and take the rest as offered. (A network made
from inside the server's own form has no way out to the internet, and the form's "public IPv4 address" switch stays
grey.)

**Then the server.** **Compute**, **Instances**, **Create instance**.

| | |
|---|---|
| Image | **Canonical Ubuntu 24.04** (22.04 or later; not "Minimal") |
| Shape | **Ampere**, `VM.Standard.A1.Flex`, with **2 OCPUs and 12 GB** of memory: the bigger of the two free kinds |
| Networking | the network you just made, its **public subnet**, and **a public IPv4 address** switched on |
| SSH keys | "Generate a key pair for me", and **save the private key** it gives you (or paste a public key of your own) |

Then **Create**, and write down the server's **public IP address**.

If it says **"Out of capacity"**, Oracle has no free servers of that kind just now. Its advice is to try again
later. Or take **the smaller free kind**: **Change shape**, **Specialty and previous generation**,
`VM.Standard.E2.1.Micro` (1 GB of memory, a share of a processor). It's enough for a handful of people:

- `setup.sh` sees the small server, gives it 2 GB of swap and gives the engine less memory;
- building takes about 6 minutes there, and the coach then uses about 190 MB at rest;
- the engine takes 3 or 4 seconds over a move, where a bigger computer takes one or two. Opening courses hardly
  notice; a long game review does.

## 2. Let the web in, at Oracle

A new server lets in nothing but SSH. In the console: **Networking**, **Virtual Cloud Networks**, your network, its
subnet, **Default Security List**, **Add Ingress Rules**. Add two rules, the same but for the port:

| | |
|---|---|
| Source CIDR | `0.0.0.0/0` |
| IP Protocol | TCP |
| Destination Port Range | `80` in one rule, `443` in the other |
| Stateless | not ticked |

(Port 80 is only for getting the certificate and for sending people on to https.)

## 3. Put the coach on it

From your own computer, with the key from step 1 and the address:

```bash
chmod 600 <your-private-key-file>
```

```bash
ssh -i <your-private-key-file> ubuntu@<the server's public IP>
```

Then, on the server:

```bash
git clone https://github.com/christian-bunn/chess-coach.git && cd chess-coach
```

```bash
./deploy/setup.sh <the server's public IP>
```

That installs Docker, opens ports 80 and 443 in the server's own firewall, makes a passcode, builds the coach and
starts it. The first time takes a few minutes. At the end it prints two things:

- **the address**, such as `https://203-0-113-7.sslip.io`;
- **the passcode**, such as `abcde-fghjk-mnpqr-stuvw`. It's shown there and kept in `deploy/.env` on the server, and
  nowhere else.

The passcode is only shown to a person at a terminal. Run any other way (by a script, or into a log), `setup.sh`
leaves it out and says how to read it. To read it at any time, on the server:

```bash
sed -n 's/^COACH_PASSCODE=//p' ~/chess-coach/deploy/.env
```

The first visit can take a minute, while the certificate is fetched.

About the address: a certificate needs a name, and [sslip.io](https://sslip.io) is a free service that gives every
IP address one. If you have a name of your own, point it at the server and give that to `setup.sh` in place of the
address.

## 4. Hand it over

Send the address and the passcode to the people it's for, by two different routes if you can. They each choose
their own name the first time they open it (2 to 20 letters or numbers), and type the same name ever after: "Sam",
"sam" and "SAM" are the same person.

On an iPhone: open the address in Safari, type a name and the passcode, then **Share**, **Add to Home Screen**.
Opened from the Home Screen it's full screen, like an app. It asks for the name and passcode once more there,
because the Home Screen keeps its own memory.

## Looking after it

Everything here is run on the server, in the `chess-coach` folder.

**Bring it up to date** (after you've pushed changes):

```bash
git pull && ./deploy/setup.sh <the same address or name as before>
```

The passcode and the progress are kept.

**Change the passcode.** Edit `COACH_PASSCODE` in `deploy/.env` (12 characters at least), then:

```bash
sudo docker compose -f deploy/docker-compose.yml up -d
```

Everyone is signed out and has to type the new one.

**See what it's doing:**

```bash
sudo docker compose -f deploy/docker-compose.yml logs --tail 50 coach
```

### What they've written to you

Run these on your own computer, in this project's folder. If the server takes a key file, put
`COACH_KEY=<your-private-key-file>` before the command.

```bash
./deploy/feedback.sh ubuntu@<the server's public IP>
```

That lists every note with who wrote it, when, the pages they'd just been on, the kind of phone, and what the
phone said about its screen (how much was showing of how much the page was laid out for: see
`frontend/src/ui/screen.ts`). `--new` on the
end lists only the ones you haven't answered. To answer one (the list says what to call it, such as `sam 3`):

```bash
./deploy/feedback.sh ubuntu@<the server's public IP> answer sam 3 "Fixed: the board is bigger on phones now."
```

They see the answer under their note, and Home tells them there is one. A note is kept with its writer's progress
(`people/<name>/feedback.json`), so it's in the copies below too. What's in a note was typed by someone else: read it
as that, not as something to do.

**Keep a copy of everyone's progress**, on your own computer (run this one there, in this project's folder):

```bash
./deploy/copy-progress.sh ubuntu@<the server's public IP>
```

It leaves `coach-progress-<date>.tar.gz` beside you, with a folder for each person inside (`people/<name>/`).
Each of them can also take a copy of their own, in the coach's Settings.

**Take someone off it.** Their progress is the folder with their name:

```bash
sudo docker compose -f deploy/docker-compose.yml exec coach rm -r /data/people/<their name, in small letters>
```

```bash
sudo docker compose -f deploy/docker-compose.yml restart coach
```

**Putting progress back**, on a new server once the coach is running there (from your own computer):

```bash
ssh ubuntu@<the new server> "cd chess-coach/deploy && sudo docker compose exec -T coach tar -C /data -xzf -" < coach-progress-<date>.tar.gz
```

```bash
ssh ubuntu@<the new server> "cd chess-coach/deploy && sudo docker compose restart coach"
```

## What Oracle may do

It's free, and it comes with conditions. From Oracle's documentation:

- **An idle server may be taken back.** A server counts as idle if, over 7 days, its processor is under 20% busy
  (95th percentile), its network under 20%, and, on the Ampere kind, its memory under 20%. One person playing
  chess for an hour a day may well count. The documentation doesn't say what notice is given.
- **An account stays open** "as long as the account has been used within the past 60 days".

So keep a copy of the progress now and then (above). If the server goes, make another, run steps 1 to 3 again, and
put the copy back. The address will be new, and so will the passcode.

## What it does and doesn't protect

- **The passcode is the lock.** It's long and made by a machine, so it can't be guessed in any sensible time, and
  guessing is slowed. It can still be passed on, so give it to people you'd trust with it.
- **A name is not a lock.** Anyone who has the passcode can type anyone else's name and see or change that
  person's progress. That's as intended: it's for a handful of people who know each other, to keep their progress
  apart, not to keep them out of each other's.
- On a phone or computer more than one of them uses, Sign out (in Settings) before the next person. What the
  browser itself keeps, such as a half-played game, is put away when a different name signs in.
- The page itself (the app's code) is given to anyone who asks. It's the same code that's public on GitHub.
- The check that it's running (`/api/health`) answers anyone, with "ok" and the engine's name.
- Your own copy, on your own computer, is not changed by any of this: it still listens only to that computer and
  has no passcode.
