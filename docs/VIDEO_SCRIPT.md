# Nestify: video script (about 7 minutes)

**A** = Ahmad, **D** = Danyal. Roughly 140 words a minute. *Italics* = what's on screen.

Before recording:
- Open https://nestify-jldy.onrender.com once so the free server is awake (the first load takes about a minute).
- Have VS Code open with the files below, and a terminal in the project folder.
- Run `set PYTHONIOENCODING=utf-8` in the terminal (Windows) so ₺ prints.
- Make the VS Code font bigger: Ctrl + = two or three times.
- Set the YouTube video to **Public** when uploading.

---

## 1. Introduction (0:00 – 0:30)

*Screen: Nestify home page.*

**A:** Hi, I'm Ahmad Ali, and this is Danyal Asfar. Our project is **Nestify**, an AI assistant that finds you an Airbnb in Istanbul near where you'll work or study.

**D:** The problem: when students or interns move to a new city, they don't know the neighbourhoods. Airbnb sorts by price or popularity, not by how close a place is to *your* office. And you can't tell which listings people actually book and which ones just sit empty. Nestify solves both: you just chat, and it gives you a ranked shortlist on a map.

---

## 2. Approach (0:30 – 2:15)

*Screen: VS Code, `ml/train_istanbul.py`.*

**D:** We combined three AI techniques. The first is **supervised machine learning**. Our data is the public Inside Airbnb dataset for Istanbul, a September 2026 snapshot with 27,232 listings. We trained a model to answer one question: *is this a place people actually book?*

**D:** We labelled a listing "popular" if it's in the top 25% for estimated nights booked in the last year. That's about 130 nights or more. We only trained on listings with at least a year of reviews, because a brand-new listing hasn't had time to get booked. That left 12,149 listings. Thirteen features go into the model: price, the review scores, guests, bedrooms, amenities, superhost, minimum nights, and distance to the centre.

**D:** We compared logistic regression with **gradient-boosted decision trees**, using a 75/25 train-test split. The boosted trees won, so that's the model every listing on the site is scored with.

*Screen: `backend/app/intake.py`, scroll to INTAKE_RULES.*

**A:** The second technique is a **large language model** for the conversation. Our assistant, Nesto, runs on Groq's GPT-OSS 120B model, with Claude as a backup. Its job is to chat naturally and pull out five things: where you'll be every day, how long, how many people, a private room or a whole place, and your budget. It returns them as structured JSON.

**A:** We don't trust the model blindly. The server checks every value. If the model guesses something the guest never said, we drop it and ask instead. If no AI service is available, a rule-based parser takes over, so the chat never breaks. And if you don't know your budget, it suggests one from real prices in that area, in lira and in Pakistani rupees.

*Screen: `backend/app/ranking.py`.*

**A:** The third part is **search and ranking**. We use a KD-tree to find nearby listings fast. Each listing gets a score: 55% how close it is to your place, 15% how far under budget it is, and 30% the model's booking score. The top 3 are highlighted.

---

## 3. Live demo (2:15 – 5:00)

### Success case: in the browser (2:15 – 3:45)

*Screen: the website.*

**D:** Let's run it on real input. I'm an intern starting in Levent.

*Type, one message at a time:*
1. `Hi! I'm starting an internship in Levent next month, kinda nervous`
2. `about 3 months, just me`
3. `not sure about budget, what's normal?`
4. `ok a private room, that sounds fine`

**D:** It reacts like a friend, gives local tips, and when I didn't know my budget, it suggested a typical price in lira and rupees instead of forcing me to answer.

*Shortlist opens.*

**A:** And here's the shortlist. Listings are on the left and the map is on the right. Your office is the pin, and the top 3 are highlighted. Hovering shows the price in lira and rupees. Each card shows the booking score from our model.

*Open the chat bubble and type `too expensive`, then `my friend is joining`.*

**A:** You can keep changing things by chatting. "Too expensive" lowers the budget, and "my friend is joining" changes the guest count. The list and the link update right away.

### Terminal: same pipeline, code visible (3:45 – 4:20)

*Screen: VS Code terminal.*

```
python docs/demo.py good
```

**D:** Here's the same flow from the terminal, against our API. You can see the conversation, the JSON the model pulled out, and the ranked listings with distance, price and booking score.

### Unsuccessful case (4:20 – 5:00)

```
python docs/demo.py bad
```

**A:** Now a case that fails: I ask for an Airbnb in **Lahore**, near my university, for two months. *(Point at the output.)* Nesto understands everything, the 60 nights, one guest, even converts 5,000 rupees to about 750 lira. But it can't help: our model and data only cover Istanbul, so it says so and no search runs. To support another city we'd need that city's listings and a model retrained on them.

*(Optional, if there's time: `python docs/demo.py bad2`.)* **A:** Another failure: eight friends want a whole flat in Bebek for 300 lira a night. Nesto warns it's unrealistic but still searches, and we get zero listings. Ideally it would suggest a fix instead.

**A:** We've seen the AI fail in other ways too. Sometimes it's too optimistic about prices. It once told a guest that 1,000 lira could work in Levent, when a typical private room there is about 2,600. That's why the server double-checks it against the real data.

---

## 4. Results & conclusion (5:00 – 6:45)

*Screen: terminal.*

```
python docs/demo.py model
```

**D:** Results. On the 3,038 listings held out for testing:
- Always guessing "not popular" gets 74.9% accuracy, because three quarters of listings aren't popular. That's the bar to beat.
- Logistic regression barely beats it: 75.6% accuracy, AUC 0.78.
- Our gradient-boosted trees reach **82.1% accuracy and an AUC of 0.878**, with 68.5% precision.

**D:** The most important features were the "value for money" review score, the overall rating and minimum nights. Listings that make you stay a month or more get booked a lot less.

**A:** What we learned:
- The hardest part wasn't the model, it was the conversation. Our first version was so strict it felt like filling a form. People want to chat, ask questions and say "I don't know". We had to stop overriding the AI's replies and let it suggest and assume, while the server quietly checks the facts.
- Filtering the data matters as much as the model. Out of 27,000 listings, about 2,800 had no or unrealistic prices, and 8,000 had never been reviewed.
- Always have a backup: if the AI is down, the rules still work.

**D:** Limitations:
- The booking score is an estimate from review activity, not real booking data.
- The model catches only about half of the truly popular listings: recall is 53%.
- Unrated, brand-new listings aren't shown at all.
- It's one snapshot of Istanbul, so prices go out of date.
- The language model can still sound confident about things it doesn't know.

**A:** Next, we'd add live data, more cities, and new listings marked as "not yet rated". Thanks for watching. That was Nestify.

---

## Files to show in VS Code

| When | File | Point at |
|---|---|---|
| Approach, ML | `ml/train_istanbul.py` | the label (top 25%), the feature list, the two models |
| Approach, LLM | `backend/app/intake.py` | `INTAKE_RULES` prompt, the `chat()` function, provider order |
| Approach, ranking | `backend/app/ranking.py` | the 55 / 15 / 30 weights |
| API | `backend/app/main.py` | `/api/chat`, `/api/search` |
| Frontend | `frontend/app.js` | map markers, hover preview with PKR |
| Demo | `docs/demo.py` | the terminal runs |
| Results | `ml/training_results_istanbul.json` | the metrics |
