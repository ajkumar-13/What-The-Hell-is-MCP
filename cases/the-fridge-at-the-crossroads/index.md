# Case: the fridge at the crossroads

> **The case.** Six farms sell eggs from locked fridges by the roadside, and members open them through an assistant. On a Saturday before sunrise, one fridge is opened three times, and nobody pays. You find out how that was possible, and at the end you decide what the farms change.

![On the left, in blue, two cards one below the other: a member's phone and the farms' office, each with an assistant. Arrows lead from both to a card called one address, and from there to three terracotta cards, copy 1, copy 2 and copy 3 of the fridge server. Arrows lead from the three copies to the fridge at the crossroads. Below stand two cards without arrows: the pass office, and a look-alike server in a dashed outline with a question mark.](diagrams/01-from-a-phone-to-the-fridge.svg)

*The way of a wish, from a phone to a fridge. The three copies take turns.*

> **Before you start.** The farms, their people and their software are invented, and so are the times and the eggs. Which request reached which copy, and the result of each plan, were computed by playing the night through in a small program.
>
> **You need:** the four posts of Part V, [post 19](mcp-019) to [post 22](mcp-022).
>
> **How it works:** nine questions. Answer each one before you open it, because the next part of the story gives the answer away.

---

## 1. Saturday, twenty to eight

Marit looks after the fridge at the crossroads. This morning its door stands ajar, and the lamp inside shines on the road. Last evening Marit put in 22 boxes of eggs. Now there are 16, and nobody has paid for the other six.

The eggs are warm. Marit throws all 16 boxes away, because nobody should get ill from a breakfast. Then an iron bar goes across the door, with a padlock and a real key. You telephone the five other farms, and they do the same. One server opens all six fridges, and you do not know yet what is wrong with it.

A hen walks by and looks at the bin.

This is how it works on a good day. A member tells the assistant on their phone: "Open the fridge at the crossroads." The assistant calls the farms' own server for the Model Context Protocol (MCP). It runs in three copies, and all of them have one address. A **balancer** behind this address hands the requests to the copies in turn. The copy whose turn it is looks at the request and unlocks the door for a minute.

Each request carries a **token**, a digital pass signed by the farms' pass office. The office is a program too. It issues passes for the fridges to members only. Since Friday it has had a second job, because the farms now send out a newsletter. Anybody may open an account and get a pass for that.

You write down four suspects:

| Suspect | What would have happened |
|---|---|
| A lent phone | A member gave their phone to somebody, who helped themselves |
| The assistant in the farms' office | On Wednesday it was connected to a stranger's recipe server, and a hidden instruction there made it open the door |
| A look-alike | The official MCP Registry has had an entry since Thursday whose name differs from yours by one letter |
| A stolen key | Somebody has the pass office's signing key, and makes passes at home |

The server's log knows no names, only the number of the account and the number of the pass. All three openings, at 05:06, 05:12 and 05:18, belong to account 5107.

> **Case question 1.** What do you check before you cross out the lent phone?
>
> - **A.** Whether a member has reported a lost phone.
> - **B.** Whether 5107 is, or ever was, the account of a member.
> - **C.** Whether all three openings came from the same phone.

<details>
<summary>Check your answer</summary>

**B.** A lent phone still sends its owner's pass, so the log would show a member's account. A does not help, because a phone that was lent is not lost. C tells you something about the phone, and nothing about its owner.

</details>

## 2. The recipe server

You compare 5107 with the list of members, old and new. It is not there, so no member's pass was used.

So how does an account that belongs to no member open a fridge? Your colleague Oskar thinks of the farms' office. The assistant there writes a stock report at two in the morning. Its log for the night shows one call to your server, which reads the stock, and none to the recipe server. After ten past two it did nothing until eight.

> **Find the mistake.** Oskar crosses the assistant out. "The recipe server was not called once. So nothing in its description can have done any harm."

<details>
<summary>Show the mistake</summary>

A description works without a call. The model reads it together with all the others, and it can change what the model does with *your* server ([post 19](mcp-019)). So the missing call to the recipe server clears nobody.

Something else in this log does. The assistant made no call to open a door, and at five it was not running. It also has the office's own account, and not 5107.

</details>

The assistant is crossed out, now for a good reason. The recipe server is disconnected anyway. Nobody in the office remembers wanting a recipe.

## 3. One letter too few

Next, the look-alike. Your server is listed as `egg-fridges`, and the stranger's as `egg-fridge`, under another namespace. The description is copied from yours. "There is our thief," says Oskar. "We report it, and we can take the bars off."

> **Case question 2.** Which finding would connect the look-alike with this night?
>
> - **A.** An opening with the pass of a member who was asleep at the time.
> - **B.** The date of the entry, because it appeared two days before the theft.
> - **C.** The copied description, because an honest author would write a new one.

<details>
<summary>Check your answer</summary>

**A.** The look-alike cannot open a door itself. Only your server can, and it wants a pass. The worst that a false server could do is to get hold of a member's pass and use it. Then the log would show that member's account. B and C make the entry suspicious, and they do not lead to any door. The registry checks who controls a namespace, and not whether a description is honest ([post 22](mcp-022)).

</details>

No member's account opened the crossroads fridge that night. And the farms' app, which the members use, connects only to the address that the farms have built in. The look-alike is installed on none of its phones.

You report the entry to the registry, because one day somebody could fall for it. But if you stopped here, nothing would keep account 5107 from opening the fridge again.

## 4. A perfectly good pass

That leaves the stolen key. The pass office keeps a list of every pass that it has issued. A home-made pass would not be on it.

This one is, under the number that stands in the log. It was issued at 04:55 to account 5107, which was opened on Friday evening. It is unaltered, and it was good for one hour. No stolen key was needed for it.

> **Find the mistake.** "Then nothing was wrong at all," says Oskar. "The pass is genuine and in date, and it comes from our own office. So 5107 was allowed to open the fridge, and has only forgotten to pay."

<details>
<summary>Show the mistake</summary>

A signature says who issued a pass, and that nobody has changed it since. It does not say what the pass is good for. The pass office has two jobs now, and nobody has asked for which of them it issued this one.

</details>

The log holds a second surprise. You have looked only at the openings so far. Here are all requests between five and half past five. Each of them asks to open a door, and the balancer notes which copy got it:

| Time | Account | Fridge | Copy | Answer |
|---|---|---|---:|---|
| 05:03 | 5107 | crossroads | 1 | refused |
| 05:05 | 5107 | crossroads | 2 | refused |
| 05:06 | 5107 | crossroads | 3 | opened |
| 05:09 | 5107 | crossroads | 1 | refused |
| 05:11 | 2214, the baker | mill | 2 | opened |
| 05:12 | 5107 | crossroads | 3 | opened |
| 05:15 | 5107 | crossroads | 1 | refused |
| 05:17 | 5107 | crossroads | 2 | refused |
| 05:18 | 5107 | crossroads | 3 | opened |
| 05:24 | 5107 | crossroads | 1 | refused |

Account 5107 made nine attempts, all with the same pass, and three succeeded.

> **Case question 3.** You want to know what the three successes have in common. How do you sort the table?
>
> - **A.** By time, because the fridge may be easier to open at certain minutes.
> - **B.** By the number of the attempt, because one in three succeeds.
> - **C.** By the copy that answered.

<details>
<summary>Check your answer</summary>

**C.** Copy 3 opened the door every time that it was asked. Copies 1 and 2 refused 5107 every time. With B, you find the third, the fifth and the eighth attempt, which is no pattern. The baker's request came in between and moved the turns by one. A leads nowhere, because one minute lies between a refusal and a success.

</details>

## 5. Three copies, two opinions

The three copies should be the same program. They got the same pass, and they disagree about it.

> **Case question 4.** Which copy is right?
>
> - **A.** Copy 3, because the pass is genuine, so the other two are too strict.
> - **B.** Copies 1 and 2, because they are two against one.
> - **C.** You cannot say yet. First you need the reason for the refusals.

<details>
<summary>Check your answer</summary>

**C.** Copies 1 and 2 could have a fault that turns honest people away. Two copies with the same fault would still be two against one. A repeats Oskar's mistake: genuine is not the same as valid here. A good server writes the reason for a refusal into its own log ([post 20](mcp-020)).

</details>

Copies 1 and 2 did write it down, six times: "Refused. Issued for: newsletter."

For whom a token was issued is called its **audience**. This pass was good for reading about hens, and somebody held it up to a fridge. Copy 3 noted only "Signature good, in date, opened."

Every copy also writes its version into the log when it starts. Copies 1 and 2 are version 1.9. Copy 3 is version 1.8. The notes for 1.9 have one line: "New: checks the audience, because the pass office will soon issue passes for the newsletter as well."

The check should have been there from the first day. But as long as the pass office issued passes for the fridges only, nobody could notice that it was missing.

Oskar installed version 1.9 on Thursday evening. You read the note from that day.

> **Find the mistake.** "Update finished. I asked our address for the version, and the answer was 1.9. The health check shows three green lights."

<details>
<summary>Show the mistake</summary>

One question to the shared address reaches one copy. Oskar asked once, and heard from copy 1 or copy 2.

The green lights are honest too. But this health check asks each copy only whether it is alive ([post 21](mcp-021)). An old copy can be in the best of health.

</details>

Copy 3 runs on a computer in a barn. On Thursday evening, in the middle of the update, somebody needed the socket for a milking machine. An hour later the computer came back with the old version. It was alive, so the balancer sent it requests again. Members noticed nothing, because all three copies accept a member's pass.

## 6. Before the bars come off

> **Case question 5.** Which plan do you sign?
>
> - **A.** Take copy 3 out now. It comes back only with the audience check, like the others.
> - **B.** Give the pass office a new signing key, so that all old passes become worthless.
> - **C.** Block account 5107 on all three copies.

<details>
<summary>Check your answer</summary>

**A.** The hole is in one place, and this closes it. Two copies are enough for a Saturday, and a newsletter pass opens nothing there, whoever holds it.

B does make the old pass worthless, but the signature was never the fault. The holder of 5107 gets a new newsletter pass with the new key, and copy 3 opens again. Meanwhile all members must log in again.

C stops 5107, and nobody else. Anybody can open another account for the newsletter within a minute, and copy 3 would accept its pass too.

</details>

Copy 3 is out at ten past nine. You take a newsletter pass of your own and ask copy 1 and copy 2 directly, each by its own address. Both refuse. Marit tries with a member's pass, and both open. At half past nine the bars come off, and Marit brings fresh eggs.

On Monday, copy 3 is to come back with version 1.9.

> **Case question 6.** From now on, when is an update finished?
>
> - **A.** When the shared address has refused a newsletter pass three times in a row.
> - **B.** When each copy, asked directly, names the new version, refuses a newsletter pass and accepts a member's.
> - **C.** When all copies have been alive for an hour after the update.

<details>
<summary>Check your answer</summary>

**B.** It asks every copy, and it asks for behaviour as well as for a number. The member's pass is needed too, because a copy that refuses everybody would pass the other test.

A looks as if it reached all three copies. You can count on that only when nobody else is asking. If two members knock between each of your tries, all three land on the same copy. C is Thursday's mistake with more patience.

</details>

The balancer gets a new rule as well. A copy that has been away gets no requests until it has passed this check. Being alive is no longer enough.

Oskar has one more idea: the open health address could show the version to everybody. You decide against it. It works without a pass, so a stranger could read there which copy is out of date. It goes on saying "ok" ([post 21](mcp-021)). The version stands in the log, and on an inner address that only the farms' own computers can reach.

## 7. Monday, with the plug in your hand

On Monday evening Oskar installs version 1.9 on copy 3. It passes all three tests, and the balancer lets it in.

Then you go to the barn, for a rehearsal with a harmless version 1.10. In the middle of the update you pull the plug yourself. The milking machine is not needed. When copy 3 comes back, it is alive, and it names version 1.9. The balancer leaves it outside, and Oskar's telephone rings: "Copy 3 is not up to date."

"I like it better when it rings," says Oskar.

## 8. The case is closed

<details>
<summary>Close the case</summary>

On Friday evening somebody opened an account for the newsletter. On Saturday at 04:55 they got a genuine pass for it, and from 05:03 on they held it up to the fridge at the crossroads. Copies 1 and 2 saw that it was issued for something else. Copy 3 had missed Thursday's update and did not look. The balancer took turns, so three of nine attempts reached copy 3, and all three opened the door.

| Suspect | Verdict | What decided it |
|---|---|---|
| A lent phone | innocent | no member's pass was used, and 5107 was never a member's account |
| The assistant in the farms' office | innocent | it made no call to open a door, and it has another account |
| The look-alike | not needed for this night, but real, and reported | no member's pass was misused |
| A stolen key | not used | the pass stands on the pass office's own list |
| The pass itself, on nobody's list | genuine, and issued for the newsletter | the reason that copies 1 and 2 wrote down |
| Copy 3, on nobody's list | opened the door | version 1.8, and a health check that asked only for signs of life |

**What you still do not know.** You do not know who held the pass. The log names an account, and an account is not a person. It may have been a thief, or a reader of the newsletter who tried the door and was surprised. You do not know either whether the same person made the look-alike.

</details>

A genuine pass answers the question "who issued this?" Ask the second question too: "for what?" And when several copies share one address, one good answer tells you about one copy.

## What to read next

- [Post 20 - Authorisation: OAuth 2.1 for MCP servers](mcp-020), if you agreed with Oskar about the genuine pass. Its Section 5 goes through the five checks that each token has to pass.
- [Post 21 - Deploying to production: containers, scaling, and observability](mcp-021), if the green lights convinced you. It shows what a health check can miss, and what else belongs to one copy alone.
- [Post 23 - Project 4: One server, every client](mcp-023) opens Part VI, where one server meets six different hosts.
