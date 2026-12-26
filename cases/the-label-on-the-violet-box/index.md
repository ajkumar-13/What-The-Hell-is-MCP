# Case: the label on the violet box

> **The case.** The lid says "without nuts", and a customer finds a hazelnut in the box. The record seems to show that somebody confirmed the label. You follow the label back through the workshop's software, and at the end you decide who and what may promise such a thing.

![Five cards in a row, joined by arrows: the kitchen's server with the recipes, the assistant at the packing desk, the label server, the printer, and the violet box. A person stands above the assistant, with an arrow in both directions. Five dashed suspects stand beside the cards: a wrong tray, an old recipe, a lost line, a failed print, and the yes of the person.](diagrams/01-from-the-recipe-to-the-lid.svg)

*The way of a label. Each suspect stands at the step where the label could have gone wrong.*

> **Before you start.** The workshop, its people and its chocolates are invented, and so are all numbers. The labels of every test were computed by a small program. Nothing here is advice on food law or allergies.
>
> **You need:** four posts of Part II, [post 06](mcp-006) to [post 09](mcp-009). The links in the answers take you to the right one.
>
> **How it works:** eight questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Saturday, ten o'clock

You look after the software of a small chocolate workshop. This morning a customer rings. They had bought a violet box for a nephew who must not eat nuts, and tried a piece themselves first. It was a hazelnut praline. It was very good, they say, and it should not have been there. The lid says:

*Violet box. Packed on Thursday 5 November. Without nuts.*

You do not look for the cause yet. Four kinds of box carry the line "without nuts", and all four leave the shelf at once. Sixty violet boxes were packed on Thursday, the first of the week, and 41 are sold. Odile, who owns the workshop, rings the 26 buyers in the order book: there may be nuts in them, so please do not eat them, and warn anybody who has had one from you. A notice on the door and the website tells everybody else, for all four kinds. It adds that anybody who feels unwell after eating one should get medical help at once.

Then you write down how a label is made:

1. The assistant at the packing desk reads the recipe from the kitchen's server.
2. It calls `print_labels`, a tool of the label server, and hands over the text of the recipe.
3. For the four boxes, the label server first asks the person at the desk to confirm the line.
4. The printing runs as a task, because sixty labels take five minutes.

The assistant's window keeps its conversations for a week. The label server keeps each call, and one word for each answer. For Thursday it says: "09:14, violet box, 60 labels, Jule: accept".

| Suspect | What would have happened |
|---|---|
| A mixed-up tray | A praline from another box landed in this one |
| An old recipe | The assistant used a copy from before a change |
| A lost line | The note about nuts disappeared when the recipe was handed over |
| The printer | The job failed, and somebody took labels that were left over |
| The yes | Somebody confirmed a line that was not true |

> **Case question 1.** What do you do first?
>
> - **A.** Ask Jule whether the box was really checked on Thursday.
> - **B.** Open some of the unsold boxes, and lay them beside the recipe.
> - **C.** Print a new label for the violet box, and see what it says.

<details>
<summary>Check your answer</summary>

**B.** Before you ask why the label is wrong, find out whether it is the label. Perhaps the box is wrong. A puts a question to a person that you cannot check yet, and it sounds like an accusation. C shows what happens today, and not what is in the boxes from Thursday.

</details>

## 2. The ninth piece

You open three of the 19 boxes that are left. Each has a hazelnut praline in the same place, the ninth. The kitchen's recipe book explains it:

| Violet box | Recipe 4, until Sunday | Recipe 5, since Monday |
|---|---|---|
| Ninth piece | violet cream | hazelnut praline |
| Nuts | none | hazelnut |

So nobody mixed up a tray. The box is just what the kitchen wanted, and the lid is wrong.

The other three kinds have had no nuts in their recipes since the summer. But since Monday hazelnuts lie on the same tables, so the notice stays up for all four kinds. Odile now rings the buyers of the other three kinds too, as far as the order book knows them, and tells the food inspector.

A changed recipe makes everybody think of an old copy. The assistant may reuse a recipe for one hour. The kitchen's server says so in a field called `ttlMs`, the time for which an answer stays fresh. There is also a paper slip under the chocolates. It lists the twelve pieces, and the same job prints it from the same recipe text. Number nine on the slip is "hazelnut praline".

> **Case question 2.** Which fact clears the old recipe?
>
> - **A.** The slip from Thursday's job names the hazelnut praline.
> - **B.** The recipe changed on Monday, and a copy is fresh for only one hour.
> - **C.** Recipe 5 was in the kitchen's book all week, without a break.

<details>
<summary>Check your answer</summary>

**A.** The slip shows which recipe the label server really had in its hands. B sounds like a proof, and it is a hint. The server says how long a copy stays fresh, and a careless client can still use it for longer ([post 07](mcp-007)). C tells you what was in the book, and not what was read.

</details>

## 3. A word in the wrong pocket

The recipe was the right one. But was it still complete? The assistant hands it over as one long text, and the tool's schema asks only for "a string". A text without the line about nuts is also a string, so nothing would have complained. [Post 06](mcp-006) has the same trap on the way back, with a result.

So you do not ask whether the call was accepted. You read what was handed over. The label server has kept it: `"recipe": 5`, twelve pieces, `"nuts": "hazelnut"`. No line is lost.

Look at what that means. At 09:12 the label server was holding the word "hazelnut". A few minutes later, it printed "without nuts".

Before you follow that, one suspect is still waiting. Labels were left over from the week before, when the violet box had no nuts. If Thursday's job had failed, somebody could have used those. The task's status is `completed`.

> **Case question 3.** What clears the printer?
>
> - **A.** The status, because a failed job would say `failed`.
> - **B.** The assistant's window, because it showed no error on Thursday.
> - **C.** The lid, because the printed date on it is Thursday's.

<details>
<summary>Check your answer</summary>

**C.** An old label has an old date. A is the trap. `completed` says that the call came to its end. If the tool itself reports a failure, the task is still `completed`, and the bad news stands inside the result ([post 09](mcp-009)). A window that looks only at the status would show no error either, so B falls with A. You look inside to be sure: no error, 60 labels printed.

</details>

## 4. One word

So the printer printed what it was told. Why did the label server not use what it knew? In August, Odile had given it a rule: "No program may promise 'without nuts'. Only a person may." It is a careful rule. So the recipe goes on the slip, and the line on the lid depends on the question alone.

This is what the person at the desk sees:

| Violet box, 60 labels. Print "without nuts"? |
|---|
| ☐ I have checked: no nuts |
| Submit, or Decline |

> **Find the mistake.** A colleague closes the folder. "Then it was Jule. The record says *accept*. Jule confirmed that there are no nuts, and there are. Somebody has to have a serious word with Jule."

<details>
<summary>Show the mistake</summary>

`accept` means that the form was sent. It does not say what was in it ([post 08](mcp-008)). The label server stored the word, and it did not store the tick. So the record cannot tell you what was confirmed, or whether anything was.

</details>

> **Case question 4.** Where can you still find out whether the box was ticked?
>
> - **A.** In `requestState`, the sealed note that the server sent along with its question.
> - **B.** In the assistant's window on the packing desk, where the form was filled in.
> - **C.** In the finished task, because it holds the result of the whole call.

<details>
<summary>Check your answer</summary>

**B.** The answer passed through the assistant on its way to the server, and its window keeps a week. A was written together with the question, so it cannot know the answer. C holds what the tool returned, "60 labels printed", and the tool said nothing about the tick.

</details>

You scroll back to Thursday. There is the form, sent at 09:14. The box is empty.

Now you try all four answers yourself, for the violet box, with plain paper in the printer:

| Answer | Stored | Printed |
|---|---|---|
| Ticked, Submit | accept | "without nuts" |
| Not ticked, Submit | accept | "without nuts" |
| Decline | decline | nothing |
| Window closed | cancel | nothing |

The label server never looks at the box. It sees `accept` and prints the promise. Until Monday that did no harm, because none of the four boxes had any nuts in it. Each lid agreed with its recipe, with or without a tick.

Above the packing desk hangs a sheet in Odile's handwriting: "No tick, no line on the lid." That is how it was meant to work. Jule says: "I packed on Thursday, yes. I remember the boxes. I don't remember the window."

> **Case question 5.** What do you write in the report?
>
> - **A.** "The form was sent with an empty box, and the server printed the line all the same."
> - **B.** "Jule overlooked the box, and so confirmed something that was not true."
> - **C.** "Jule left the box empty on purpose, and wanted a lid without the line."

<details>
<summary>Check your answer</summary>

**A.** Both halves can be shown: the form is in the window, and your test repeats the rest. B and C say what went on in Jule's head, and they contradict each other. The evidence fits both. It also fits a third story, in which nobody read the question at all.

</details>

## 5. Three plans

On Saturday evening, three plans lie between the empty chocolate papers.

> **Case question 6.** Which one do you sign?
>
> - **A.** The question gets a red frame, NUTS in capital letters, and two more sentences.
> - **B.** The server reads the tick. Without a tick, the lid comes without the line.
> - **C.** The lid takes its nuts from the recipe. Without a tick, nothing is printed.

<details>
<summary>Check your answer</summary>

**C.** Now two things have to agree, the kitchen's book and a person at the desk. For the violet box, the lid says "contains hazelnut". The tick has a new meaning too: "I have compared the trays with this recipe."

B repairs the fault that you found, and you need that repair. But think of somebody who ticks the box out of habit. The lid would say "without nuts" again, although the kitchen's book knows better. And without a tick, a box with hazelnuts would go out with no word about them. A changes nothing for Thursday: with a red frame around an empty box, the same line is printed.

</details>

Your colleague builds it the same night, and is a little too quick.

> **Find the mistake.** "I take the nuts from the recipe text that the assistant hands over. If it has no line about nuts, then there are none, and the lid says so."

<details>
<summary>Show the mistake</summary>

Two suspects that you had crossed out are back. They were innocent on Thursday, and that says nothing about next week. An old copy would now go straight onto the lid. And a lost line would be read as "no nuts". That is Thursday's mistake in a new place: something is missing, and the program takes it for a promise.

</details>

So the label server looks into the kitchen's book itself, each time. It asks by which recipe this batch was made, because a tray from Sunday can be packed on Tuesday. If the book says nothing about nuts, or the tick is missing, it prints nothing and calls a person. And it stores the whole answer, with the tick.

On Monday you try it, again on plain paper:

| Batch | Form | Printed |
|---|---|---|
| Recipe 5 | not ticked | nothing |
| Recipe 5 | ticked | "contains hazelnut" |
| Recipe 4 | ticked | "without nuts" |
| No word about nuts in the book | ticked | nothing |

The server still cannot see into a box. If a tray really is mixed up, and somebody ticks without looking, the lid will be wrong. And the hazelnuts are still on the workshop's tables. So "without nuts" stays off all lids until the food inspector has seen the kitchen and says whether the workshop may promise it at all. Until then, none of the four kinds is sold.

## 6. The case is closed

<details>
<summary>Close the case</summary>

On Monday the violet box got a new recipe with a hazelnut praline. On Thursday the form for its labels was sent with an empty box. The label server took the word `accept` for a yes and printed "without nuts". It stored only that word. Nobody had noticed the fault before, because until Monday every such lid had agreed with its recipe anyway.

| Suspect | Verdict | What decided it |
|---|---|---|
| A mixed-up tray | innocent | the same praline in three boxes, and recipe 5 asks for it |
| An old recipe | innocent on Thursday | the slip from the same job names the praline |
| A lost line | innocent on Thursday | the text that was handed over says "hazelnut" |
| The printer | innocent | Thursday's date on the lid, and no error inside the task |
| The yes | there was none, and that is the cause | an empty box, sent and stored as `accept` |

**What you still do not know.** You do not know whether Jule read the question. You also do not know where all the boxes are. By Monday evening, 35 of the 41 had come back or been thrown away. Six are still somewhere, so the notice stays on the door.

</details>

A record that somebody answered is not a record of the answer. So store what was said, and not only that something was said. And when a program asks a person to confirm something, look at what the program already knows. If it knows better, it should say so and not ask.

## What to read next

- [Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008), if you wanted to have a word with Jule. It shows the three actions, and what each one leaves open.
- [Post 09 - Tasks: work that outlives a single request](mcp-009), if you trusted the word `completed`.
- [Post 10 - Building your own MCP client](mcp-010) opens Part III, on the other side of the conversation.
