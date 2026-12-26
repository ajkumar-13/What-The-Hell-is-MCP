# Case: the bells at ten past three

> **The case.** In the middle of the night, the bells of a church tower play a dance. A lock should have kept them silent, and the logbook shows one harmless request for that minute. You find out what rang the bells, and at the end you decide where the lock belongs.

![Two callers on the left, the guest desk and the town's assistant, send requests to a gateway with a logbook. The gateway passes them to the tower server, which gives orders to the drive, and the drive rings the bells. A laptop is connected to the tower server directly, and a keyboard to the bells. Four dashed suspects stand beside the assistant, the gateway, the tower server and the keyboard.](diagrams/01-from-the-callers-to-the-bells.svg)

*Every way to the bells that the town knows of, and the places where the four suspects stand.*

> **Before you start.** The town, its people and its bells are invented. The strokes, sizes and times were computed by playing the story through in a small program.
>
> **You need:** the four posts of Part I, [post 01](mcp-001) to [post 04](mcp-004). The links in the answers take you to the right one.
>
> **How it works:** nine questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Saturday, half past seven

You look after the software of a small town, and that includes the church tower. Twenty-three bells hang at the top. In the ringing room below them stands a keyboard, which Wendel, the keeper, plays by hand. There is also a drive, a set of motors that swing the hammers. It has no buttons and no memory, and it plays only what the **tower server** sends.

The tower server speaks MCP and has two tools, `list_melodies` and `play_melody`. Two callers use it:

- **The town's assistant.** People write to it, and it asks them for a yes before it rings anything.
- **The guest desk,** a page of the tourist office. Visitors look through the melodies there and order one for a certain minute. A small program, written by a former apprentice, sends each order on time.

Both go through a **gateway**. It writes every request into a logbook, and it holds the night lock: between 22:00 and 07:00 it refuses `play_melody`. Only Wendel's laptop goes around the gateway: for repairs, it is plugged into the tower server with a cable.

This morning at ten past three, the bells played the Miller's Polka from beginning to end. The baker was up anyway and enjoyed it. The rest of the town has written to you.

Wendel wants to climb up to the bells and look. Not yet. The hammers are heavy, they give no warning, and nobody knows what will move them next. You switch the motors off on the ground floor, hang your own padlock on the switch, and put the key in your pocket. A note on the church door says that the bells are silent for now.

Then you open the logbook. The whole night has one line:

| Time | From | Tool | Size | Gateway |
|---|---|---|---:|---|
| 03:10:00 | guest desk | `list_melodies` | 310 bytes | let through |

Somebody looked at the list of melodies. You write down four suspects:

| Suspect | What would have happened |
|---|---|
| A hand in the tower | Somebody sat down at the keyboard in the dark |
| The wrong server | A call meant for the music school, whose server also has a `play_melody`, went to the tower |
| A memory | Somebody asked for the polka on Friday, and the tower server played it later |
| The harmless request | It did more than its line in the logbook says |

> **Case question 1.** What do you look at first?
>
> - **A.** The logbook of the whole week, to see who likes the Miller's Polka.
> - **B.** The two counters in the ringing room, one for the keys and one for the motors.
> - **C.** The list of people who have a key to the tower.

<details>
<summary>Check your answer</summary>

**B.** One look tells you whether a hand or the motors did it, and the ringing room is safe, far below the hammers. A shows what was asked for, and not what moved the hammers. C gives you names before you know whether anybody was there at all.

</details>

## 2. Two hundred and thirty-six strokes

On most evenings, Wendel writes both counters into the tower book. You compare:

| Counter | Friday, 22:00 | Saturday, 07:40 |
|---|---:|---:|
| Keys | 48,210 | 48,210 |
| Motors | 91,604 | 91,840 |

Nobody touched the keys. The motors made 236 strokes, and the Miller's Polka has exactly 236. (An old clockwork strikes the hour, and neither counter sees it.) The tower door was locked at 22:05 and opened again at 07:20, says its record. Wendel's laptop spent the night at Wendel's home.

So the drive played, and the first suspect is gone.

> **Find the mistake.** A colleague from the town hall has read the logbook. "The gateway numbers its lines, and none is missing. The only line of the night is a look at the list. So no request rang the bells, and the tower server must have done it by itself."

<details>
<summary>Show the mistake</summary>

No gap means that no line is missing. It does not mean that each line says what happened. The server may have acted by itself. That is a story to test, and not a result.

</details>

## 3. Names and memories

The music school takes five minutes. Its server and the tower's are both connected to the town's assistant, and both offer `play_melody`. But this host shows its model two different names, `school.play_melody` and `tower.play_melody`, as [post 02](mcp-002) recommends. Its own record has no call after 21:12, and the guest desk knows only the tower.

The memory is harder to dismiss. On Friday at 16:20, somebody did ask the assistant for the Miller's Polka. Wendel was oiling the motors just then and had switched them off, so the tower server answered with an error. Did it keep the order, and try again later?

You find three facts. The tower's computer starts afresh every night at 02:00. The tower server writes nothing to the disk. And in all its code, one line gives orders to the drive. It belongs to the tool `play_melody`, which runs only when a request calls it.

> **Case question 2.** What do these facts tell you about the memory?
>
> - **A.** The order for the polka reached the server after 02:00.
> - **B.** The server may still have kept Friday's order until ten past three.
> - **C.** The restart does not matter, because the protocol forbids a server to remember.

<details>
<summary>Check your answer</summary>

**A.** At 02:00 the server forgot whatever it knew, and there was no other place to keep an order, so B is out.

C relies on a rule. In [post 03](mcp-003), each request brings along everything that is needed, and a server concludes nothing from earlier ones. But this server was made at home. The rule tells you what it should do, and the restart tells you what it could not do.

</details>

So the order came with a request after 02:00. Only one request came. Its line says `list_melodies`, and that tool cannot move a hammer. Two things that you believe do not fit together.

## 4. An hour that you know

The logbook is your only witness for the night.

> **Case question 3.** How do you find out whether you can believe it?
>
> - **A.** You check once more that no line is missing.
> - **B.** You ask the maker of the gateway whether a logbook can be wrong.
> - **C.** You compare it with an hour in which somebody heard what rang.

<details>
<summary>Check your answer</summary>

**C.** By day there is a second witness: Wendel was in the tower on Friday and wrote down what rang. A says nothing about what stands in a line. B tells you what can happen, and not what did.

</details>

You lay Friday's page of the tower book beside the logbook:

| Time | What Wendel heard | Line in the logbook |
|---|---|---|
| 11:00 | Morning Song, for the market | assistant, `play_melody`, 308 bytes |
| 14:12 | nothing | guest desk, `list_melodies`, 283 bytes |
| 15:00 | The Cuckoo Waltz, for a ninetieth birthday | guest desk, `list_melodies`, 308 bytes |

At three in the afternoon the bells rang, and the logbook says that somebody looked at a list. By day the gateway lets both through, so nobody had compared. The size differs too: a real look at the list has 283 bytes, and the request of the night had 310.

How can a gateway write down the wrong tool? A request over the web is like a letter in an envelope. The body, inside, says which tool to run. Two headers on the outside, `Mcp-Method` and `Mcp-Name`, repeat it, so that a gateway can sort the letters without opening them. The town's gateway reads the outside only. The tower server opens the envelope and does what the body says.

> **Case question 4.** How do you see what the guest desk really sends?
>
> - **A.** Shut the desk out for one night, and listen whether the bells stay silent.
> - **B.** Order a melody there with the motors off, and keep the whole request, outside and inside.
> - **C.** Compare the sizes of all requests that it sent this week.

<details>
<summary>Check your answer</summary>

**B.** It shows both halves of one real request, and nobody is woken. A tells you who sent the request, which you know. C tells you how much was in the envelope, and not what.

</details>

At nine o'clock your test order goes out. The motors stay still, but the small display on the drive says "Morning Song", so the order has come all the way. For this one test, the gateway kept the whole request:

| Where | What it says |
|---|---|
| Outside, `Mcp-Name` | `list_melodies` |
| Inside, the tool | `play_melody` |
| Inside, the melody | Morning Song |

The former apprentice remembers. At first the page could only show the list, and the header was typed in by hand. When ordering was added in August, the body was changed and the header was forgotten.

The tower server should have caught this. A server that reads the body must refuse a request whose header says something else, with the error `-32020` ([post 04](mcp-004)). This one never compared the two.

## 5. Ten past three

Why at that hour? The guest desk keeps its orders for one day, and last night's is still there: "Saturday, 03:10, the Miller's Polka. For the moment when we come out of the church! Ilka and Bram."

The wedding is today, at half past two. The page counts the day in twenty-four hours, and they had meant 15:10.

> **Find the mistake.** Your colleague objects. "With MCP, a person has to agree before a tool runs. The assistant always asks me. So at ten past three somebody must have pressed yes."

<details>
<summary>Show the mistake</summary>

The question comes from the host, the application that you are using, and the protocol cannot make a host ask ([post 01](mcp-001)). The assistant is one host. The guest desk is another. It has no model and no window for a yes, and it sends its orders by the clock.

A request does not say whether anybody was asked ([post 02](mcp-002)).

</details>

Nobody meant any harm, and the couple still expects a polka today. Wendel looks at the clock and starts to practise.

## 6. Where the lock belongs

Three plans lie on the table.

> **Case question 5.** Which one do you sign?
>
> - **A.** The guest desk makes its headers from the finished body, so that the two always agree.
> - **B.** At night the gateway refuses everything from the guest desk, whatever the envelope says.
> - **C.** The tower server refuses an envelope that does not fit its letter, and has a night lock of its own.

<details>
<summary>Check your answer</summary>

**C.** It works for every caller, and it stands at the last place that an order has to pass.

A is needed as well, because the server would now refuse every order from the desk. But A alone trusts the next home-made program to be just as careful. B would have saved last night's sleep. It does nothing about another caller with a wrong header, and by day the logbook would go on telling stories.

</details>

A missing header counts as one that does not fit. The server compares first, then looks at its own clock, and only then speaks to the drive.

> **Find the mistake.** Your colleague wants to save some work. "If envelope and letter must agree, the gateway can trust the envelope again. So its night lock is good enough, and the server needs no clock."

<details>
<summary>Show the mistake</summary>

Think of the laptop on the cable. It does not pass the gateway at all, so a perfectly honest `play_melody` from there would ring at midnight. The gateway's lock may stay as a second fence. But the server is the one place that every order for the drive has to go through.

</details>

At ten past three in the afternoon, Wendel plays the Miller's Polka by hand, and Ilka and Bram come out of the church. The counter of the keys goes up by 236.

On Sunday the new server is ready. At 22:05, with the motors still off, you try it:

| Request | What happens |
|---|---|
| The desk's old one: outside a list, inside a polka | the server refuses, `-32020` |
| The same, with an honest header | the gateway refuses: night lock |
| An honest `play_melody` from the laptop | the server refuses: silent until 07:00 |
| An honest `list_melodies` | the list arrives |

The drive's display stays dark each time. On Monday the guest desk gets its new headers, and it now tells people that no melody can be ordered for the night. Then you take your padlock off the switch.

## 7. The report

The mayor has one more question: "How often has the logbook been wrong since August?" The gateway keeps the size of a request for only seven days. In that time, the guest desk has 31 lines that say `list_melodies`. Nineteen of them have 283 bytes, and twelve have more.

> **Case question 6.** What do you write?
>
> - **A.** "Twelve of last week's 31 lines were more than a look at the list. What the older ones hide, we cannot say."
> - **B.** "Twelve lines were wrong each week, which makes a few hundred since August."
> - **C.** "One line was wrong, because the bells rang at a forbidden hour only once."

<details>
<summary>Check your answer</summary>

**A.** It says what you counted, and where the counting ends. The size is enough here, because a look at the list always has 283 bytes. B takes one week for all weeks. C counts the harm and not the mistakes: the line about the Cuckoo Waltz was just as wrong, and it woke nobody.

</details>

## 8. The case is closed

<details>
<summary>Close the case</summary>

A couple ordered a polka for 03:10 and meant the afternoon. The guest desk sent the order with an old header that said `list_melodies`. The gateway locked and logged by the header, so it let the request through. The tower server went by the body and rang the bells, without comparing the two. By day the same fault did no harm, so nobody saw it.

| Suspect | Verdict | What decided it |
|---|---|---|
| A hand in the tower | innocent | the keys' counter stood still, and the motors made the 236 strokes of the polka |
| The wrong server | innocent | the assistant keeps the two names apart, and its record has no call that night |
| A memory | innocent | the restart at 02:00, with nothing on the disk and nothing in the drive |
| The harmless request | the cause | a list on the outside, and a melody on the inside |

**What you still do not know.** You do not know how many earlier lines in the logbook are wrong. The tower book helps a little, but on many days nobody was there to write.

</details>

If a lock and a machine read two different places, the lock guards the wrong one. So ask of every guard which words it reads, and whether they are the words that will be acted on. And before you trust a logbook about a night, test it on a day.

## What to read next

- [Post 04 - Transports: stdio and Streamable HTTP](mcp-004), if the envelope surprised you.
- [Post 02 - The architecture: hosts, clients, and servers](mcp-002), if you agreed that somebody must have pressed yes. It sorts out what the host has to do, and what only the server can.
- [Post 05 - Your first MCP server](mcp-005) opens Part II, where you build a server yourself.
