# A copy of the coach on a server

Chess Coach is made to run on your own computer, for you. This folder puts **a second copy** on a small server, so
that one other person can use it from their phone at any time. Their copy has its own progress and nothing of yours
is on it.

It's written for Oracle Cloud's Always Free server, which costs nothing. Any Linux server with Docker would do.

What the copy has that yours doesn't:

- **https**, from [Caddy](https://caddyserver.com), which gets and renews the certificate by itself;
- **a passcode**, made on the server when it's set up. Until it has been typed, the server gives out the page itself
  and nothing else: no games, no progress, no engine. A browser that has typed it is remembered for 90 days from
  when it last used the coach. After eight wrong tries from one place, the sign-in stops answering for 15 minutes;
- nothing else open: the coach's own port can't be reached from outside, and it doesn't list what it can be asked.

The rules are in `backend/app/access.py`, and tested in `backend/tests/test_access.py`.

## Before you start

- **An Oracle Cloud account.** Signing up asks for a mobile number and a credit card, to know who you are. Oracle's
  documentation says the card "will not be charged unless you upgrade your account"; it's authorised for about 1 US
  dollar when you sign up, and that's reversed.
- **This code on GitHub.** The server gets the code with `git clone`, so what you want it to run has to be pushed.
- About half an hour.

## 1. Make the server

In Oracle's console: **Compute**, **Instances**, **Create instance**.

| | |
|---|---|
| Image | **Canonical Ubuntu 24.04** (22.04 or later; not "Minimal") |
| Shape | **Ampere**, `VM.Standard.A1.Flex`, with **2 OCPUs and 12 GB** of memory: all of what's free |
| Networking | as offered: a new network, a public subnet, **a public IPv4 address** |
| SSH keys | "Generate a key pair for me", and **save the private key** it gives you |

Then **Create**, and write down the server's **public IP address**.

- If it says **"Out of host capacity"**, Oracle has no free servers of that kind just now. Its advice is to try
  another availability domain, or later.
- The other free shape (`VM.Standard.E2.1.Micro`, 1 GB) is too small: the coach and its engine use about 650 MB by
  themselves.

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

The first visit can take a minute, while the certificate is fetched.

About the address: a certificate needs a name, and [sslip.io](https://sslip.io) is a free service that gives every
IP address one. If you have a name of your own, point it at the server and give that to `setup.sh` in place of the
address.

## 4. Hand it over

Send the address and the passcode to the one person it's for, by two different routes if you can.

On an iPhone: open the address in Safari, type the passcode, then **Share**, **Add to Home Screen**. Opened from
the Home Screen it's full screen, like an app. It asks for the passcode once more there, because the Home Screen
keeps its own memory.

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

**Keep a copy of their progress**, on your own computer (run this one there, in this project's folder):

```bash
./deploy/copy-progress.sh ubuntu@<the server's public IP>
```

It leaves `coach-progress-<date>.tar.gz` beside you. They can also take a copy themselves, in the coach's Settings.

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
  (95th percentile), its network under 20%, and, on this kind of server, its memory under 20%. One person playing
  chess for an hour a day may well count. The documentation doesn't say what notice is given.
- **An account stays open** "as long as the account has been used within the past 60 days".

So keep a copy of the progress now and then (above). If the server goes, make another, run steps 1 to 3 again, and
put the copy back. The address will be new, and so will the passcode.

## What it does and doesn't protect

- Whoever has the passcode has that copy: they can see and change everything in it. It's one copy for one person.
  Two people on one copy share one set of progress.
- The passcode is long and made by a machine, so it can't be guessed in any sensible time, and guessing is slowed.
  It can still be passed on, so give it to someone you'd trust with it.
- The page itself (the app's code) is given to anyone who asks. It's the same code that's public on GitHub.
- The check that it's running (`/api/health`) answers anyone, with "ok" and the engine's name.
- Your own copy, on your own computer, is not changed by any of this: it still listens only to that computer and
  has no passcode.
