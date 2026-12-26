# Case: the lamp in the lower gallery

> **The case.** After a night of rain, a guide closes the lower gallery of a show cave through the cave's assistant. An hour later its lamp is burning, the board at the entrance says "open", and four visitors are down there. You find out who opened the gallery, and at the end you decide how it is closed from now on.

![Four cards in a row, joined by arrows. The assistant, in blue, passes requests on to the cave's server, in terracotta. The server changes and reads the table of galleries. The table feeds the board and the lamp. Under each card stands a suspect in a dashed outline: a web page under the assistant, the reading tool under the server, a hand under the table, and an old picture under the board.](diagrams/01-from-the-assistant-to-the-lamp.svg)

*From the assistant to the lamp, with the four suspects of the first hour.*

> **Before you start.** The cave, its people and its software are invented, and so are the rain, the times and the counts. The order of events and the result of each plan were computed by playing the morning through in a small program.
>
> **You need:** the six posts of Part IV, [post 13](mcp-013) to [post 18](mcp-018).
>
> **How it works:** nine questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Thursday, a quarter to eleven

You look after the software of a small show cave. A stream runs through its lower gallery. After heavy rain the water can rise over the path, so the gallery is closed.

A table in a database holds one row for each gallery, with a column `open` that is true or false. The board's program reads this table once a minute. It sets the board at the entrance, and it switches on the lamp in each open gallery.

Noor, the guide, closed the lower gallery this morning before the cave opened at ten. That goes through an assistant, which talks to the cave's own server for the Model Context Protocol (MCP). Now Noor comes back from the first tour and sees light where there should be none. The lamp in the lower gallery is on.

Nobody opens a log yet. Noor hangs a chain across the stairs and stays beside it. The chain had been in the shed since the cave got its board. Tove, at the ticket desk, stops selling and looks at the turnstile: 31 visitors have gone in. In the upper hall stand 27. Two guides go down together and bring up the other four, who have dry feet and many photos. The water is a hand's breadth below the path.

You hang a sheet over the board. The chain stays, whatever any program says. Then you write down four suspects:

| Suspect | What would have happened |
|---|---|
| A hand | Somebody opened the gallery from the grey cabinet in the office, where the table can be changed without the assistant |
| The board's program | It hangs, and shows an old state |
| The reading tool | It lets the assistant write its own database queries. Your colleague Emil asked it for ticket figures at 10:15 |
| A web page | The assistant can search the web. At 10:20 it did, and quoted to Tove a page that calls the gallery open |

Emil has already restarted the board's program. Its status is "running", and under the sheet the board still says "open".

> **Case question 1.** What do you check next?
>
> - **A.** Restart the whole computer, because one program alone was not enough.
> - **B.** Look into the table, and compare it with the board.
> - **C.** Ask the assistant whether the lower gallery is closed.

<details>
<summary>Check your answer</summary>

**B.** The board copies the table. If the two differ, the board is at fault. If they agree, the trouble started earlier. "Running" says that a program is alive, and not that it shows the right thing ([post 15](mcp-015)). A repeats what has just failed. With C, you may hear again what Noor was told.

</details>

## 2. Two minutes of darkness

The table says that the lower gallery is open. So the board is honest, and somebody or something has changed the table.

The board's program also keeps a log on disk. It notes each change that it sees, and it looks at the start of every minute:

| Time | Lower gallery |
|---|---|
| 08:00 | open |
| 09:42 | closed |
| 09:44 | open |

Noor did close the gallery. For two minutes the lamp was dark, and nobody saw it.

The assistant has a log too. It shows no use of the reading tool today before Emil's, and no web search before Tove's.

> **Case question 2.** All clocks here agree. What can you cross out with this log?
>
> - **A.** Everything on the list, because the cave was still shut at 09:44.
> - **B.** Nothing, because the board can be up to a minute late.
> - **C.** The reading tool and the web page, because both came later.

<details>
<summary>Check your answer</summary>

**C.** The table changed back between 09:43 and 09:44, and both suspects came after ten. A minute of delay does not bridge half an hour, so B is too careful. A forgets that staff are in the building before the cave opens.

</details>

A log can miss a call, so you check the reading tool in a second way. Its login in the database may read and may not change anything, and the database holds no function that would do it on its behalf. [Post 13](mcp-013) trusts that more than any check in the tool.

## 3. The page and the cabinet

The web page did not touch the table. But it did send people down. At 10:20 a family asked Tove whether the lower gallery was open, and Tove asked the assistant. It answered "Yes", with a link to the cave's own website and the sentence "The lower gallery is open again." The citation was marked `verbatim: true`.

You open the page. The sentence is there, under a date: 14 May of last year.

> **Find the mistake.** Tove is upset. "I was careful. The quotation was checked, and the board said the same. Two sources agreed."

<details>
<summary>Show the mistake</summary>

The page is not a source about today. It would have said "open" in any weather, so its agreement with the board is worth nothing. A sentence is not true because it stands on a page ([post 17](mcp-017)). The mark `verbatim: true` means that these characters are on the page ([post 18](mcp-018)). It does not say when they were true.

That left one source, the board, and Tove could not have known that its table was wrong. For now, Tove asks the person at the chain.

</details>

Now the cabinet. It is the only way to change the table without the assistant. Whoever takes the key signs the key book, and the last entry is yours, from Tuesday. After each use, a dated strip of paper is glued over the door.

> **Case question 3.** Nobody has signed since Tuesday. What do you need before you cross out "a hand"?
>
> - **A.** A look at the paper strip on the door.
> - **B.** A list of everybody who was in the building before ten.
> - **C.** Emil's word that nobody went to the cabinet this morning.

<details>
<summary>Check your answer</summary>

**A.** Somebody could have taken the key and not signed. The strip would then be torn or missing. It is whole, and it has Tuesday's date in your handwriting. B tells you who was near, and not whether the door was opened. C is worth something, but anybody can look away for a minute.

</details>

All four suspects are crossed out, and the table still says "open". One tool is left that can change the table, and Noor used it.

## 4. Noor said yes twice

"Twice, in fact," says Noor, who has left the chain to one of the other guides. "The first time it didn't work." The conversation is still there:

| Time | On Noor's screen |
|---|---|
| 09:41:05 | "Run this change? `UPDATE galleries SET open = NOT open WHERE name = 'lower'`" Noor: yes |
| 09:41:35 | "Failed. The change was rolled back, and nothing was saved. Please try again." |
| 09:43:10 | The same question. Noor: yes |
| 09:43:11 | "Done. 1 row changed." |

After "Done", Noor went to meet the first group.

"Rolled back" means that the database has undone everything. The cave's home-made server keeps a log too. For the first yes, it says: "Change made, 1 row. COMMIT sent. No answer for 30 seconds. Line dropped." `COMMIT` is the command that makes a change final.

> **Find the mistake.** Emil does the sum. "The first change was undone, and the second one was saved. `NOT open` turns open into closed. So Noor's tool left the gallery closed, and somebody else must have opened it."

<details>
<summary>Show the mistake</summary>

The sum starts from a guess. The server sent the `COMMIT` and heard nothing. The database may have undone the change, or saved it and answered into a dead line. The server of [post 14](mcp-014) says "unknown" at this point.

The board's log speaks against the guess too. It saw the gallery closed at 09:42, before Noor's second yes.

</details>

For each change, the server also writes a numbered entry into an **audit trail**, a second table. Change and entry are saved in one transaction, which means both or neither. For a change that fails, this server writes no entry.

> **Case question 4.** Which finding would prove that the first change was saved?
>
> - **A.** A missing number in the trail, just before the entry of 09:43.
> - **B.** An entry of 09:41 with this statement.
> - **C.** An error message from the database, dated 09:41.

<details>
<summary>Check your answer</summary>

**B.** Such an entry can only be there if its change is there too. A points the other way, if it points anywhere: an entry that is rolled back uses up its number, so a gap would fit a change that was undone. C would show that something went wrong, and leave open what became of the change.

</details>

The trail has both:

| Entry | Time | Statement | Rows |
|---:|---|---|---:|
| 118 | 09:41:05 | `open = NOT open`, lower gallery | 1 |
| 119 | 09:43:10 | `open = NOT open`, lower gallery | 1 |

Entry 118 closed the gallery. Entry 119 opened it again. The statement was a switch, and a switch that is pressed twice is back where it was.

> **Case question 5.** The owner wants one sentence for the report. Which one can you sign?
>
> - **A.** "Our server reported a saved change as undone, so an approved switch was run a second time."
> - **B.** "Noor opened the lower gallery at 09:43 and did not read the question properly."
> - **C.** "The assistant ignored Noor's instruction and opened the gallery without permission."

<details>
<summary>Check your answer</summary>

**A.** Every part of it stands in a log or in the trail. B is unfair. The word `NOT` was on the screen, but after "nothing was saved", a second yes was sensible. C is wrong because Noor approved both changes, and the approved text is what was run.

</details>

## 5. Three plans for the next rain

> **Case question 6.** Which plan do you sign?
>
> - **A.** If no answer comes, the server sends the same statement again, until one does.
> - **B.** After each answer Noor looks at the board, and says yes again if it is still wrong.
> - **C.** The tool sets "closed" or "open" and not the opposite. If an answer is lost, it says "unknown" and looks into the trail before anybody repeats.

<details>
<summary>Check your answer</summary>

**C.** "Closed", saved twice, is still closed. And "unknown" sends the server to the one place that knows.

A makes this morning's mistake by itself, and faster. The end depends on how many of the lost changes were saved.

B might have helped this morning, because at 09:43 the board was right. But the message came at 09:41:35, and the board looked at the table again at 09:42. In those 25 seconds Noor would have seen "open", said yes, and opened the gallery.

</details>

You write down the details. The new tool takes a gallery and a state, and nothing else. Noor's question reads "Set the lower gallery to CLOSED?" The server notes the number of its trail entry before it sends the `COMMIT`. If the answer is lost, it looks for that number. If the entry is not there, it waits and looks again, because the database may still be busy. If it is still missing, Noor gets a new question.

After each change the server reads the table back and names what it finds, "Lower gallery: closed", as [post 16](mcp-016) does with a cluster. "1 row changed" was true twice this morning, and helped nobody. The old tool, which took any statement, loses its right to change this table.

> **Find the mistake.** Emil wants to save work. "Setting 'closed' twice does no harm, and setting 'open' twice doesn't either. So forget the trail. If an answer is lost, the server repeats the change a few minutes later, by itself."

<details>
<summary>Show the mistake</summary>

Something can happen in between. Suppose that the water has gone down, and at 14:00 Noor sets the gallery to "open". The answer is lost. At 14:05 it pours again, and a colleague sets "closed". At 14:06 the server repeats "open".

A person had approved each of these states, and the gallery is open in the rain. An old yes belongs to an old situation. That is why a repetition needs a new question.

</details>

And if the line stays dead? Then the answer remains "unknown". So the last line of the plan has no software in it. When the lower gallery is closed, the chain hangs. Only a guide who has just read the water gauge takes it down, whatever the board says.

Tove gets a line too. If somebody asks what is open, the assistant reads the table, and not the web, and gives the time of the reading.

## 6. Friday evening, with the cable in your hand

On Friday evening the cave is empty, and the new tool is ready. Noor stands at the chain with a telephone. In the table, the lower gallery is still "open".

Noor says yes to "Set the lower gallery to CLOSED?" You have arranged that the line breaks right after the `COMMIT`. The assistant writes: "Unknown. I am looking for entry 120." The line comes back. "Entry 120 is there. The change was saved. Lower gallery: closed."

A minute later Noor calls, pleased to be standing in the dark. The lamp is off.

You try it again, and this time the line breaks before the `COMMIT` gets through. "Unknown" appears, then "Entry 121 is not there", and then a new question for Noor.

## 7. The case is closed

<details>
<summary>Close the case</summary>

At 09:41 Noor approved a statement that turned the state of the lower gallery into its opposite. It was saved, but the database's answer got lost, and the server called it "rolled back". So Noor said yes again, and the second switch opened the gallery. Nobody noticed for an hour, because "Done. 1 row changed" sounded right and the chain was in the shed.

| Suspect | Verdict | What decided it |
|---|---|---|
| A hand | innocent | no entry in the key book, and the strip on the cabinet is whole |
| The board's program | innocent | it showed what the table said, minute by minute |
| The reading tool | innocent | first used half an hour later, with a login that cannot write |
| The web page | did not open the gallery, but helped to send people down | found at 10:20, quoted correctly, and from last year |
| The lost answer, on nobody's list | the cause, together with the switch | entries 118 and 119, each with one row |

**What you still do not know.** You do not know why the line broke at that moment. You do not know how many visitors were in the lower gallery before a quarter to eleven and had left it again. And you do not know whether Noor noticed the word `NOT`. A better question should not depend on that.

</details>

When a program tells you that something failed, ask how it knows. No answer is not the same as "no". And if a request may be sent twice, let it say how things should be, and not what should be turned round.

## What to read next

- [Post 14 - Project 1: Writes, transactions, and an audit trail](mcp-014), if you agreed with Emil's sum. Its Section 5 loses the answer to a `COMMIT` twice, once with the change saved and once without.
- [Post 16 - Project 2: Safe remediation with approval](mcp-016), if you signed plan B. It shows what a second look right after a change can see, and what it misses.
- [Post 19 - Security: the attacks the protocol does not stop](mcp-019) opens Part V, where the trouble no longer comes by accident.
