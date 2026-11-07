"""Developmental milestones and play ideas, from birth to 2 years.

The milestones are adapted from the CDC's "Learn the Signs. Act Early." checklists (2022 edition).
Each one is something most children (about 3 in 4) do by that age, so a milestone not seen yet at its
age is something to mention at the next check-up, not a verdict. The play ideas are everyday things
that help children get to the next set.

Written about a boy; `words()` switches the pronouns for a girl.
"""

import re

AREAS = {
    "social": "Social and feelings",
    "talk": "Talking and understanding",
    "think": "Learning and thinking",
    "move": "Moving and using hands",
}

# months: {area: [milestone, ...]}
CHECKLISTS = {
    2: {
        "social": ["Calms down when spoken to or picked up", "Looks at your face", "Seems happy to see you when you walk up",
                   "Smiles when you talk to or smile at him"],
        "talk": ["Makes sounds other than crying", "Reacts to loud sounds"],
        "think": ["Watches you as you move", "Looks at a toy for several seconds"],
        "move": ["Holds head up when on tummy", "Moves both arms and both legs", "Opens hands briefly"],
    },
    4: {
        "social": ["Smiles on his own to get your attention", "Chuckles when you try to make him laugh",
                   "Looks at you, moves or makes sounds to keep your attention"],
        "talk": ["Coos: makes sounds like \"oooo\" and \"aahh\"", "Makes sounds back when you talk to him",
                 "Turns his head towards your voice"],
        "think": ["Opens his mouth when he sees the breast or bottle, if hungry", "Looks at his hands with interest"],
        "move": ["Holds head steady without support when held", "Holds a toy when you put it in his hand",
                 "Swings his arm at toys", "Brings hands to mouth", "Pushes up onto elbows on his tummy"],
    },
    6: {
        "social": ["Knows familiar people", "Likes to look at himself in a mirror", "Laughs"],
        "talk": ["Takes turns making sounds with you", "Blows raspberries", "Makes squealing noises"],
        "think": ["Puts things in his mouth to explore them", "Reaches to grab a toy he wants",
                  "Closes his lips to show he doesn't want more food"],
        "move": ["Rolls from tummy to back", "Pushes up with straight arms on his tummy",
                 "Leans on his hands to support himself when sitting"],
    },
    9: {
        "social": ["Is shy, clingy or fearful around strangers", "Shows several faces: happy, sad, angry, surprised",
                   "Looks when you call his name", "Reacts when you leave: looks, reaches for you or cries",
                   "Smiles or laughs at peek-a-boo"],
        "talk": ["Babbles \"mamamama\" and \"babababa\"", "Lifts his arms up to be picked up"],
        "think": ["Looks for things when they drop out of sight", "Bangs two things together"],
        "move": ["Gets to sitting by himself", "Moves things from one hand to the other",
                 "Rakes food towards himself with his fingers", "Sits without support"],
    },
    12: {
        "social": ["Plays games with you, like pat-a-cake"],
        "talk": ["Waves bye-bye", "Calls a parent \"mama\", \"dada\" or another special name",
                 "Understands \"no\": pauses or stops when you say it"],
        "think": ["Puts something in a container, like a block in a cup", "Looks for things he saw you hide"],
        "move": ["Pulls up to stand", "Walks holding on to furniture", "Drinks from an open cup you hold",
                 "Picks things up between thumb and pointer finger"],
    },
    15: {
        "social": ["Copies other children while playing", "Shows you something he likes", "Claps when excited",
                   "Hugs a soft toy", "Shows you affection: hugs, cuddles or kisses"],
        "talk": ["Says one or two words besides \"mama\" or \"dada\"", "Looks at a familiar thing when you name it",
                 "Follows directions given with a gesture and words", "Points to ask for something or for help"],
        "think": ["Uses things the right way, like a phone, cup or book", "Stacks at least two small things, like blocks"],
        "move": ["Takes a few steps on his own", "Feeds himself some food with his fingers"],
    },
    18: {
        "social": ["Moves away from you but checks you're close by", "Points to show you something interesting",
                   "Puts his hands out to be washed", "Looks at a few pages of a book with you",
                   "Helps you dress him: pushes an arm through or lifts a foot"],
        "talk": ["Says three or more words besides \"mama\" or \"dada\"", "Follows one-step directions without gestures"],
        "think": ["Copies you doing chores, like sweeping", "Plays with toys in a simple way, like pushing a car"],
        "move": ["Walks without holding on", "Scribbles", "Drinks from an open cup, spilling sometimes",
                 "Feeds himself with his fingers", "Tries to use a spoon", "Climbs on and off a sofa or chair alone"],
    },
    24: {
        "social": ["Notices when others are hurt or upset", "Looks at your face to see how to react to something new"],
        "talk": ["Points to things in a book when you ask", "Says two words together, like \"more milk\"",
                 "Points to at least two body parts when you ask", "Uses gestures like blowing a kiss or nodding yes"],
        "think": ["Holds something in one hand while using the other", "Tries switches, knobs or buttons on a toy",
                  "Plays with more than one toy at a time"],
        "move": ["Kicks a ball", "Runs", "Walks up a few stairs, with or without help", "Eats with a spoon"],
    },
}

# Everyday play that helps towards each checklist (keyed by the checklist it leads to).
PLAY = {
    2: ["Hold him close and talk softly: faces are his favourite thing to look at",
        "A little tummy time a few times a day while he's awake and you're watching",
        "Answer his sounds and smile back: it's his first conversation"],
    4: ["Tummy time with your face or a bright toy just in front of him: it builds head and arm strength",
        "When he coos, coo back, then pause so he can answer",
        "Hang or hold a toy where he can swing at it and grab it",
        "Make faces and sounds for him to copy, and laugh together"],
    6: ["Put a toy just out of reach on his tummy, so he reaches and starts to roll",
        "Look in a mirror together and name what you see",
        "Copy his raspberries and squeals, and take turns",
        "Sit him supported on your lap or in cushions so he practises balance"],
    9: ["Play peek-a-boo and hide a toy under a cloth for him to find",
        "Sit him on the floor with toys around him so he reaches and twists",
        "Name people and things all day: \"Here's Mummy\", \"That's your cup\"",
        "Give him two safe things to bang together"],
    12: ["Play pat-a-cake and wave bye-bye together",
         "Let him cruise along a sturdy sofa, with toys at the far end",
         "Offer small, soft finger foods to practise picking up with thumb and finger",
         "Put blocks in a cup and tip them out, again and again"],
    15: ["Read picture books together: point, name and wait for him to point too",
         "Give simple directions with a gesture: \"Give me the ball\"",
         "Walk hand in hand; barefoot indoors helps balance",
         "Let him feed himself, mess and all"],
    18: ["Let him help with easy chores, like putting socks in the basket",
         "Give him a chunky crayon and big paper",
         "Offer an open cup and a spoon at meals",
         "Name body parts at bath time and let him point"],
    24: ["When he says one word, say it back with one more: \"milk\", \"more milk\"",
         "Kick and roll a ball to each other",
         "Practise stairs holding hands",
         "Name feelings: \"You're sad, the tower fell down\""],
}

CHECKPOINTS = sorted(CHECKLISTS)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def words(text: str, sex: str) -> str:
    if sex == "boy":
        return text
    swap = {"he": "she", "him": "her", "his": "her", "himself": "herself", "He": "She", "His": "Her"}
    return re.sub(r"\b(he|him|his|himself|He|His)\b", lambda m: swap[m.group(1)], text)


# Every milestone once, with a stable code: "4m-brings-hands-to-mouth".
ALL = [{"code": f"{months}m-{slug(text)}", "months": months, "area": area, "text": text}
       for months, areas in CHECKLISTS.items() for area, items in areas.items() for text in items]
BY_CODE = {m["code"]: m for m in ALL}
