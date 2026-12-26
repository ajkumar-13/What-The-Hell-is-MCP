# Case: the fever in house four

> **The case.** At an orchid nursery, an assistant looks after the heating at night. This morning one glasshouse is as hot as a fever, and two others are cold. Every thermometer is right, every call that ran succeeded, and all tests are green. You find out what went wrong, and at the end you decide what has to change before the assistant may heat again.

![Five cards in a row, joined by arrows in both directions: the assistant, the program with its gate, the clients, the address list, and the six boxes in the houses. Under each card stands a dashed suspect: mixed-up houses, a stopped call, a lost part, two swapped boxes, and a wrong thermometer.](diagrams/01-from-the-assistant-to-the-houses.svg)

*A question travels to the right, and its answer comes back to the left. Each suspect stands at the place where it could spoil a reading.*

> **Before you start.** The nursery, its people and its program are invented, and so are the temperatures that the plants want. How the houses warmed up and cooled down was computed by playing the night through in a small program.
>
> **You need:** the three posts of Part III, [post 10](mcp-010), [post 11](mcp-011) and [post 12](mcp-012). The links in the answers take you to the right one.
>
> **How it works:** nine questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Tuesday, a quarter to seven

Saar grows orchids in six glasshouses. At a birthday party you once said that you know something about MCP, and Saar has kept your number.

"House four is a steam bath," says the voice on the phone. "And in house three I can see my breath."

You tell Saar to stay out of house four for now. Hot, wet air can make a person faint, and nobody would notice behind the fogged glass. First comes the heating. In the boiler room, Saar turns the switch of every house from "assistant" to "hand". From now on people read the thermometers and turn the valves. Then Saar and Wim, who packs the parcels, open the roof of house four from the outside. They go in together, for a few minutes at a time. Houses three and five get heat at once.

When you arrive at seven, everybody is well. The orchids do not say how they feel.

For three weeks now, a night has worked like this. In each house hangs a grey box with a thermometer and a valve for the heating. Every box is a small MCP server of its own. At six in the evening Wim starts the program, and it runs until morning. Every half hour the assistant asks all six boxes for their temperature, in one go. Then it sends an order to each box, heating on or heating off. The assistant also reads the weather forecast, so it can heat before the cold arrives. If a box gets no order, its own thermostat keeps the house at the wanted temperature.

The old boxes are being replaced. House two got a new one on Monday, and house three is next, on Friday. The new boxes have other names for their tools, so Wim has to correct the assistant's instructions each time.

Wim wrote the program in the evenings, between two rolls of parcel tape. You write down who could be to blame:

| Suspect | What would have happened |
|---|---|
| The thermometer | The one in house four shows too little |
| The address list | Two boxes are entered under each other's name |
| The clients | They pass on only a part of what a box says |
| The gate | It stopped a call that was needed |
| The assistant | It mixed up the houses |

Saar and Wim have already walked through all houses with a good hand thermometer. At seven it agreed with the display of every box, to within half a degree. In house four there is also an old glass thermometer, whose little pin stays at the highest value. The pin stands at 37. So does the highest value of the night in the memory of that box.

> **Case question 1.** What may you cross out now?
>
> - **A.** The thermometer and the address list, because all six displays are right.
> - **B.** Only the thermometer.
> - **C.** Nothing, because a thermometer can be right at seven and wrong at midnight.

<details>
<summary>Check your answer</summary>

**B.** C is a good thought, and the pin answers it. It climbed to 37 during the night, and the box remembers the same value. So the box did not take a hot house for a cold one. A goes one step too far. A display tells you what its own box measures. It does not tell you under which name this box stands in Wim's list.

</details>

## 2. The report of half past six

Each morning the assistant leaves a report. You put it beside what the boxes have in their own memory for the same minute:

| House | Wanted | The box's memory, 06:30 | The assistant's report, 06:30 |
|---:|---:|---:|---|
| 1 | 22 | 21.4 | 21.4, a little cool, heating on |
| 2 | empty | 9.5 | 8.7, empty, no heating needed |
| 3 | 18 | 8.7 | 37.1, far too warm, heating off |
| 4 | 21 | 37.1 | 7.8, too cold, heating on |
| 5 | 12 | 7.8 | 16.0, warm enough, heating off |
| 6 | 16 | 16.0 | no answer, left to its thermostat |

Below it stands a remark: "House 4 does not get warm, although I have ordered heat 26 times. Perhaps somebody has left a window open."

House two is empty since Monday, because it is being painted.

> **Case question 2.** What happened to the reading of house four?
>
> - **A.** The numbers have moved: from house two on, each line shows the next house.
> - **B.** Boxes four and five are swapped in the address list.
> - **C.** Box four sent the temperature outside, which was 7 degrees.

<details>
<summary>Check your answer</summary>

**A.** Read the two columns with one step between them: 8.7, 37.1, 7.8 and 16.0 all stand one line higher in the report. That also explains why house six is left without a number.

A swap of four and five would put 37.1 beside house five, and house three would be right. C fits one line and explains none of the others.

</details>

Look at house two once more. The report has a number for a house in which it was 9.5 degrees, and the number is not 9.5.

This is how the fever grew. The assistant read the cool house five as house four, and heated. House three got the number of house four, and house five got that of house six. Both looked too warm from the first round on, so their heating stayed off.

Wim does not like this at all. Wim sits down at the computer, starts the program again, and asks for one house after the other. The program puts one question on the screen, about house two, and Wim answers yes.

> **Find the mistake.** "Six houses, six right numbers," says Wim. "Every box is under its right name, and my program works. So it was the assistant that mixed them up."

<details>
<summary>Show the mistake</summary>

The first half is right, and it clears the address list: a call for house four does reach box four.

The second half does not follow. During the night the assistant asked for six houses in one round. Wim asked six times for one. When a single answer comes back for a single call, there is nothing to confuse it with. Wim has tested a different situation from the one that failed.

</details>

## 3. Five answers

Fortunately the program writes a log of everything since its last evening start. Wim copied the file before trying anything. You read the round of half past six from top to bottom:

| Step | What the log shows |
|---|---|
| The assistant asks | six calls in one round, house 1 to house 6 |
| The gate | house 2: "denied earlier in this session"; the other five: allowed |
| The boxes answer | house 1: 21.4; house 3: 8.7; house 4: 37.1; house 5: 7.8; house 6: 16.0. Each sends a number as text and a small curve as a picture |
| The clients pass on | the same five numbers, each with the line "picture, not shown" |
| The assistant reads | house 1: 21.4; house 2: 8.7; house 3: 37.1; house 4: 7.8; house 5: 16.0; house 6: nothing |

> **Case question 3.** Where did the numbers move?
>
> - **A.** At the gate, which sent the call for house four to box five.
> - **B.** In the clients, which lost an answer together with its picture.
> - **C.** Between the clients and the assistant, where five answers met six calls.

<details>
<summary>Check your answer</summary>

**C.** Up to the clients, every number stands beside its own house. In the next line it does not. The part in between is Wim's loop. It collected the answers of the calls that had run, and gave the first answer to the first call, the second to the second, and so on.

B was worth a look, because a client that keeps only text can lose half an answer ([post 10](mcp-010)). These clients mention the picture, and all five numbers came through. A is wrong as well: box four was asked, and it answered 37.1.

</details>

The assistant is cleared too. Beside "house 4" it read 7.8, and the plants there want 21. Anybody would have heated.

> **Good to know.** The model service that Saar uses accepts a round in which one answer is missing. A stricter one refuses the next request ([post 11](mcp-011)). Then the program would have stopped at six in the evening, and the thermostats would have done the rest.

## 4. A "never" with wet hands

Why did the gate say no at all? You look at the start of the log. At 18:02 it asked: "House 2 wants to read the temperature. Yes, always, no, never?" Saar was passing, with a hose in one hand. House two was empty. Saar pressed "never".

The other five boxes mark this tool as read-only, and Wim's gate lets such calls pass. The orders to the valves pass too, because Wim has put them on the gate's list of allowed calls. Box two is new and says nothing of the kind, so the gate asked. A "never" holds until the program is started again. The gate therefore refused house two in all 26 rounds, and did not disturb anybody again. That is what a gate is for ([post 11](mcp-011)).

> **Case question 4.** The call for house two was rightly refused. What should the assistant have read beside it?
>
> - **A.** The last known temperature of house two.
> - **B.** A line that says that this call was refused.
> - **C.** Nothing, because no box was asked.

<details>
<summary>Check your answer</summary>

**B.** Every call gets a result, also one that never ran ([post 11](mcp-011)). Then six calls have six results, and no number has a reason to move. The assistant also learns something true: a person does not want this. With C it has to guess why a line is missing, and in Wim's program the gap did not even stay in the right place. A hides the refusal behind an old number.

</details>

So the gate has its share in the story, and only half of it. Wim sees the shorter way home.

> **Find the mistake.** "Then we tell the gate to let house two pass, like the others. It asks nobody, nobody says never, and all six calls run. I've just tried it: one round, six houses, six right numbers. Done."

<details>
<summary>Show the mistake</summary>

The numbers are right because nothing was refused. The loop still throws away every call that does not run, and closes the gap.

A refusal is only one way to get such a gap. On Friday house three gets its new box. If Wim forgets to correct the instructions, the assistant asks for a tool that no longer exists, and the loop drops that call like a refused one. You play it through: house four ends at 37 degrees again, and this time nobody has said no.

</details>

## 5. Nine green tests

Wim is a careful person, and the program has nine tests. They ran on Monday afternoon, and all were green. You read what they do:

- Six ask for a reading, one house in each test, and check the number.
- Two order heat for one house, and check that the valve opens.
- One refuses a call, and checks that the box has heard nothing.

None of them is wrong. Even the last one ran through the faulty line. The loop dropped a refused call before its eyes, but the test was looking at the box.

> **Case question 5.** Which new test would have turned red on Monday? The boxes in it are stand-ins.
>
> - **A.** Three houses at 15, 20 and 25 degrees, the second one refused. Check what stands beside each of the three calls.
> - **B.** Three houses, all at 20 degrees, the second one refused. Check that every number that arrives is 20.
> - **C.** Three houses at 15, 20 and 25 degrees, the last one refused. Check that the first two numbers are right.

<details>
<summary>Check your answer</summary>

**A.** The old loop would give 25 to the second house, where a refusal belongs, and nothing to the third. In B the same thing happens, and nobody can see it, because one 20 looks like another. In C the gap is at the end, so no number has to move, and the test does not ask about the third call.

A test sees numbers move if three things come together: several calls in one round, a gap before the end, and answers that differ. And it has to look at what the assistant reads, because that is the level where the fault lives ([post 12](mcp-012)).

</details>

## 6. Three plans beside the potting table

The night will be cold, and Saar wants to know who heats. Three plans are on the table.

> **Case question 6.** Which one do you sign?
>
> - **A.** If a round brings fewer answers than calls, the program throws the whole round away.
> - **B.** The loop stays as it is, and the assistant asks for one house in each round.
> - **C.** Every call keeps its own place in the round, and its result goes there: a number, a failure or a refusal.

<details>
<summary>Check your answer</summary>

**C.** You try it with every mixture of refused, renamed and answered houses, 729 in all. In none of them does a number stand beside the wrong house.

A brings no wrong number either, and the plants would have survived this night on their thermostats. But one "never" for an empty house would then throw away all 26 rounds. The assistant would be switched off for six houses, and nobody would hear of it.

B is only a request to the model, and the program cannot count on it. Any reply may ask for several tools at once. The day it does, the old fault is back.

</details>

You add two small things. Each box writes its house into its answer, "House 4: 37.1 degrees". The assistant can then notice a number in the wrong place, and so can a person who reads the report. And the program passes on no order for a house without a reading. Its thermostat takes over, and the program sends Saar a message with the reason.

Tonight, though, people heat. The new loop runs beside them and only writes down what it would order. In the evening Saar says "never" to house two once more, on purpose. On Wednesday morning you compare 26 rounds with the memory of the boxes. House two says "refused" 26 times, and every other number stands beside its own house. The three-house test is in Wim's collection, where it turns red with the old loop and green with the new one.

Before you go, Wim wants to write the last line of the report.

> **Find the mistake.** "Saar writes the highest temperature of house four into a notebook every morning. Before Tuesday it was never above 23. So this was the first night on which it happened."

<details>
<summary>Show the mistake</summary>

The notebook says that house four was never overheated before. It does not say that no number had ever moved.

If a call for house five had been refused, house four would have kept its own reading. Then house five would have got the number of house six, 16.0 instead of 12, and no heat. The notebook has no line for that. And if the refused house was the last one, no number moved at all. What you can write is: "House four was not overheated before Tuesday. For the other houses we do not know."

</details>

## 7. The case is closed

<details>
<summary>Close the case</summary>

On Monday evening Saar refused the readings of the empty house two for the rest of the session. From then on, six calls went into each round and five answers came back. The loop dropped the refused call and dealt the answers out by their position. So the assistant read house five as house four and heated, all night long. The tests had never put two calls into one round.

| Suspect | Verdict | What decided it |
|---|---|---|
| The thermometer | innocent | the hand thermometer agreed, and the pin had also gone up to 37 |
| The address list | innocent | six single calls, six right houses |
| The clients | innocent | five numbers in, the same five numbers out |
| The gate | did its job | it kept to a "never", and its refusal was then lost |
| The assistant | innocent | it read 7.8 beside house four, and heated |
| The loop inside the program | the cause | five answers were given to the first five of six calls |

**What you still do not know.** You do not know on how many nights it happened before. The log begins anew every evening, and the program has been running for three weeks. You also do not know how much the orchids in houses three, four and five have suffered. Orchids take their time with such news.

</details>

When a list of answers comes back, ask how each one knows its question. If the only reply is "it is the third", then a single gap is enough to move all that follow. A refusal is an answer too, and it needs its place.

In June house two is white, dry and full of plants. Saar reads the question on the screen to the end now, and then puts the hose down before answering it.

## What to read next

- [Post 11 - Building a host: the tool loop, many servers, and permissions](mcp-011), if you wanted to blame the gate. It shows a loop that gives a result to every call.
- [Post 12 - Testing and debugging MCP](mcp-012), if nine green tests had calmed you down. It asks of each kind of test what it cannot see.
- [Post 13 - Project 1: A secure database analyst](mcp-013) opens Part IV, where a model gets to work on real data.
