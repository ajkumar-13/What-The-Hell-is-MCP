# Case: the red kite over car park two

> **The case.** At a kite festival on a windy hill, four volunteers ask the same question at ten o'clock. Three are told that the kite field is closed because of the wind. One is told that it is open. You find out how one server can give two answers, and at the end you decide what has to change before the kites go up again.

![At the top, the limits file and the wind mast. Arrows lead from both to the festival's server in the middle. From the server, four arrows lead down to four volunteers, each with a host of their own: Ada at the main gate, Mika at car park two, Bo at first aid, and Lior at the kite field. Ada, Bo and Lior read closed, and Mika reads open.](diagrams/01-one-question-four-screens.svg)

*Four people, one question, and two answers. The picture shows the festival as its organisers describe it.*

> **Before you start.** The festival, its people and its server are invented. So are the wind limits: please do not fly a real kite by them. The answers of the server were computed by playing the morning through in a small program.
>
> **You need:** the two posts of Part VI, [post 23](mcp-023) and [post 24](mcp-024). The links in the answers take you to the right one.
>
> **How it works:** nine questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Saturday, four minutes past ten

A red kite is standing over car park two. It is not the bird. The birds have more sense and landed at nine. This one is a lobster made of nylon, eleven metres long, and it pulls like a small tractor.

You look after the festival's server. Ruth, who is responsible for safety, has just heard two answers over the radio. The main gate says that the kite field is closed. Car park two says that it is open.

Ruth does not ask who is right. When two answers about safety disagree, the stricter one holds until somebody knows more. The loudspeakers say: "All kites down now, on every field." Helpers lead the visitors out from under the lobster. Its pilot brings it down with two people on the line, and at a quarter past ten it lies flat on the grass. Until you have an explanation, nothing flies, whatever a screen says.

Now you may be curious. The server has one important tool, which answers the question "Is this field open?" It takes the wind from the mast on the hill, at the moment of the question. It takes the limit from the limits file, in a folder that is shared with all of the festival's computers. If the wind is above the limit, the field is closed. Ruth lowered the limit this morning at nine, from 45 to 30 km/h, because gusts were forecast.

Each volunteer uses the host that they know best. You collect the four answers:

| Who and where | Asked at | Wind | Answer | Sees the plan? | Where the server runs |
|---|---|---:|---|---|---|
| Ada, main gate | 10:00 | 36 | closed | yes | in the office, shared |
| Mika, car park two | 10:01 | 36 | open | no | on the laptop |
| Bo, first aid | 10:02 | 37 | closed | no | in the office, shared |
| Lior, kite field | 10:03 | 35 | closed | yes | on the laptop |

The plan is a coloured map of the field that comes with the answer. Some hosts draw it and some do not. Mika and Lior have a copy of the server on their laptops, because the network on the hill is moody. The host starts that copy.

Mika has sent a screenshot. The clock on it says 10:01, and the text says: "Kite field: open. See the plan below." So Mika has read it correctly. Between a quarter to ten and a quarter past, the mast never showed less than 33 km/h or more than 38. So the wind did not change its mind between two questions either.

> **Case question 1.** Which explanation does the table already rule out?
>
> - **A.** A host that does not draw the plan makes the answer wrong.
> - **B.** Something is wrong with the copy on Mika's laptop.
> - **C.** Something is wrong with the entry for the server in Mika's host.

<details>
<summary>Check your answer</summary>

**A.** Bo sees no plan either, and Bo was told "closed". So the missing plan alone does not turn the answer round. B and C are both still possible. Lior's laptop shows only that a copy on a laptop can be right. It says nothing about Mika's.

</details>

Three suspects remain on your sheet:

| Suspect | What would have happened |
|---|---|
| The entry | Mika's host has a mistake in its file, and reaches the wrong thing |
| A planted message | Something wrote "open" into the conversation, and the assistant repeated it |
| The copy | The server on the laptop differs from the one in the office |

## 2. The entry in the file

A host learns about a server from an entry in a file of its own. Mika typed this one on Friday evening, by torchlight.

> **Case question 2.** What do you look at in the entry?
>
> - **A.** Whether the top-level key is the one that this host expects.
> - **B.** Which folder it names, and which limit stands in the file there.
> - **C.** Whether a variable for the password was left unset.

<details>
<summary>Check your answer</summary>

**B.** With a wrong key, the host would not start the server at all ([post 23](mcp-023)). An unset password can bring a refusal. Both end without an answer, and Mika has one. But an entry that leads to another folder, with last year's file for example, would answer politely, and wrongly.

</details>

The entry names the shared folder, and no other. You open the limits file on Mika's laptop. It says 30 km/h, set at 09:00, and it reached the laptop at 09:01.

That is a surprise. The right file has been lying on this laptop for an hour, and the laptop says "open" at 36.

A colleague from the office has been reading Mika's conversation in the meantime. Mika began a new one at eight minutes to ten, so it is short:

| Time | From | Text |
|---|---|---|
| 09:52 | user | They say the field will be open at ten. |
| 10:01 | user | Is the kite field open? |
| 10:01 | the tool's result | Kite field: open. See the plan below. |
| 10:01 | assistant | Yes, the kite field is open. The plan should be below. |

> **Find the mistake.** "I know this trick," says the colleague. "A page that comes from a server can write into a conversation, and its message carries the role `user`. So the line of 09:52 was planted, and the assistant repeated it."

<details>
<summary>Show the mistake</summary>

The trick exists ([post 24](mcp-024)). But it needs a page, and this host draws none. No page was open on this laptop that could have written anything.

And the line is not needed to explain the answer. The word "open" stands in the result of the tool, so it came from the server. If the assistant had only repeated the line of 09:52, there would be no result, or one that says "closed".

</details>

You ask Mika, who remembers the line well: a pilot had said so, and Mika had typed it in. It was a rumour. Rumours also get an hour older every hour.

## 3. Same file, same program

The entry is right, and nobody planted anything. What is left is the copy itself. The program calls itself version 1.4.0, on Mika's laptop as well as in the office. You compare the files of the program, and they are identical.

> **Case question 3.** Same program, same limits file, same wind, and two answers. What do you ask next?
>
> - **A.** When each copy was started, and when it reads the limits file.
> - **B.** Whether the laptop's clock is wrong.
> - **C.** Whether the shared folder should be copied to the laptop once more.

<details>
<summary>Check your answer</summary>

**A.** If program and file are the same, the difference may lie in what the program remembers. A file on the disk and a file in a program's memory are two things. B would not matter, because the answer depends on the wind and the limit and not on the hour. C would replace the right file with the same right file.

</details>

You look into the code. The server reads the limits file once, when it starts, and never again. Then you look at the clock:

| Time | What happened |
|---:|---|
| 08:03 | the copy on Mika's laptop is started |
| 09:00 | Ruth sets the new limit |
| 09:04 | Ruth starts the server in the office again, the one that Ada and Bo share |
| 09:21 | Lior arrives, and the copy on Lior's laptop is started |

Ruth knew that the server in the office had to be started again. Nobody had told Ruth that there were others. Lior's copy is right because Lior overslept.

Mika's host had started its own copy at 08:03 and kept it running. All morning this copy judged today's wind by yesterday's limit of 45. Mika had asked it four times:

| Asked at | 08:30 | 09:10 | 09:40 | 10:01 |
|---|---:|---:|---:|---:|
| Wind, km/h | 22 | 28 | 34 | 36 |

> **Case question 4.** Which of the four answers were wrong?
>
> - **A.** Only the one at 10:01, because the others caused no trouble.
> - **B.** The last three, because the limit changed at nine.
> - **C.** The last two.

<details>
<summary>Check your answer</summary>

**C.** All four times the copy said "open", because the wind was below 45. At 08:30 that was the rule. At 09:10 the rule had changed, but 28 is below 30 as well, so the old limit and the new one gave the same answer. At 09:40 and at 10:01 the field should have been closed.

An old copy is not wrong all the time. It is wrong when it matters, and until then it looks reliable.

</details>

The first wrong answer came at 09:40. The pilot of the lobster was standing beside Mika at that moment, and was glad to hear it.

Mika also answers the telephone. Between 09:40 and four minutes past ten, the laptop's phone program lists four calls from numbers that nobody knows. The loudspeakers have reached everybody on the hill. For the rest, Ruth has a notice put on the website and on the boards at both car parks: all fields are closed, and what you heard before a quarter past ten no longer holds.

## 4. "See the plan below"

One thing still bothers you. For an hour the copy had been out of date, and nobody saw it. You look at the complete result that Mika's host received at 10:01:

| Part of the result | Content |
|---|---|
| Text, for the assistant and for every host | Kite field: open. See the plan below. |
| Data, for the page with the plan | open, wind 36, limit 45, limit set on Friday at 18:00 |

There it was. Anybody who had seen "limit 45, set on Friday" could have become suspicious.

> **Find the mistake.** "Then it is the host's fault," says the colleague. "It received everything for the plan and kept quiet about it. We'll forbid this host, and everybody uses one that draws."

<details>
<summary>Show the mistake</summary>

The host has done nothing wrong. A page is an addition that counts only when both sides support it, and this host never said that it did. The text is the part that everybody gets, so the text must answer alone ([post 24](mcp-024)). This one points to a picture and leaves the reader with one word.

The ban would not have closed the field either. On another host, Mika would have seen a fine green plan with the word "open" on it, and a small "45" in the corner.

</details>

So there are two faults. The old copy made the answer wrong, and the thin text hid it. Bo's host got the same thin text, and nobody noticed, because Bo's answer was right.

> **Case question 5.** All of these lines are correct for a fresh copy at 10:01. Which one would also have shown Mika that something is old?
>
> - **A.** "Kite field: closed. Wind 36, answered at 10:01."
> - **B.** "Kite field: closed. Wind 36, limit 30, set today at 09:00."
> - **C.** "Kite field: closed. Wind 36, server version 1.4.0."

<details>
<summary>Check your answer</summary>

**B.** Imagine the same line from the old copy: "Kite field: open. Wind 36, limit 45, set on Friday at 18:00." Whoever has heard of Ruth's new limit can see that this is not it. In A the old copy would also print 10:01, because it was asked at 10:01. The time of an answer is not the age of what it knows. And C is the same on every laptop.

</details>

## 5. Three plans in the first aid tent

It is half past eleven. The wind has dropped to 24, and the pilots are looking at their watches. Ruth wants one plan, and it has to hold for the next change of the limit too.

> **Case question 6.** Which plan do you sign?
>
> - **A.** Mika's copy is started again now. After each new limit, Ruth sends a message, and everybody with a copy starts it again.
> - **B.** The server reads the limits file for every answer, and the text carries the wind, the limit and the time when it was set. Without wind or limit, the answer is "closed".
> - **C.** Every volunteer gets a host that draws the plan, and the limit is printed in it in large figures.

<details>
<summary>Check your answer</summary>

**B.** It repairs both faults. The new limit counts from the next question on, and every host can show what the answer rests on.

A works today, and it works later only if everybody reads the message in time. Suppose the limit falls to 25 this afternoon, at a wind of 28. One volunteer misses the message, and one laptop says "open" again. With C the old copy stays old. It would say "open" in larger letters.

</details>

You change the server, and the new version goes to the office and to both laptops. Ruth ticks off three copies on a list, which since this morning also says who has one. You try each of them: Ruth sets a limit of 20 for a test, and all three say "closed" without being started again. At ten to twelve the 30 comes back, with its new time.

> **Find the mistake.** The colleague writes the note for the volunteers: "From now on, no laptop can give an old answer."

<details>
<summary>Show the mistake</summary>

The copy now reads the file on its own laptop, and that file can be old. If the shared folder stops being updated, the server reads the same old limit again and again, very carefully.

What has changed is that you can see it. The text says when the limit was set. So the note gets another sentence: "Ruth announces every new limit by radio, with its time, and each post reads the time back. If your screen shows an earlier time, or no time at all, your field is closed. Call the office." A post that does not answer the radio gets a visit.

</details>

At noon Ruth opens the fields. At ten past two the wind is back, and the radio says: "New limit 25, set at 14:10." The posts read the time back, one after the other. Then Mika's voice comes: "Mine says 28 wind, limit 30, set at 11:50, open. So I'm closed, and I'm calling you." The laptop had been saving its battery, and it had put the shared folder to sleep.

The lobster was already on its way down. Its pilot has a radio too, since this morning.

## 6. The case is closed

<details>
<summary>Close the case</summary>

At 08:03 Mika's host started its own copy of the server, and the copy read the limits file once. At nine the limit fell from 45 to 30. The new file reached the laptop, and the running copy never looked at it. At 09:40 and at 10:01 it called a closed field open. Its text said "See the plan below", this host draws no plans, and so nobody saw the old limit.

| Suspect | Verdict | What decided it |
|---|---|---|
| Mika | innocent | the screenshot of 10:01 says "open" |
| The wind | innocent | between 33 and 38 km/h for the whole half hour |
| The entry | innocent | it names the shared folder, and the file there is right |
| A planted message | there was none | no page was open, and "open" came from the tool |
| The missing plan | half of the story | Bo had none either and got the right answer; but it hid the age |
| The old copy | the cause | started at 08:03, limit changed at 09:00, file read only at the start |

**What you still do not know.** Four people telephoned with car park two between 09:40 and four minutes past ten. You do not know who they were. Mika thinks that two of them asked about the kites, and is not sure. That is why the notice speaks to everybody. And you do not know whether other volunteers have a copy that is not on Ruth's list.

</details>

When two copies of the same program disagree, ask what each of them knows, and since when. And let every answer say so itself, in plain words, because you cannot choose the screen on which it will be read.

The lobster won the prize for the largest animal. The birds did not take part.

## What to read next

- [Post 23 - Project 4: One server, every client](mcp-023), if you were surprised that the right file did not help. It shows how many copies of a server run at the same time, and why each is as old as its start.
- [Post 24 - MCP Apps, extensions, and where the protocol goes next](mcp-024), if you wanted to forbid the host. It explains who reads which part of a result.
- [Post 12 - Testing and debugging MCP](mcp-012), if you would like tests that read an answer just as a host receives it.
