"""The words of the push notifications: (title, body) pairs, one pool for each type.

A message from NOTIFICATION_MESSAGES goes out without a look at the user's day, so it must be true for
everybody: it never says that something is missing, late or lost. It never
judges food, weight or a day off. The health facts follow the public NHS advice."""

Message = tuple[str, str]

_TIPS: tuple[Message, ...] = (
    # Small steps
    ("Small steps. Steady growth.", "Pick one small thing for today. That is enough."),
    ("One small thing", "What is the easiest healthy choice today? Start with that one."),
    ("A tip from the fox", "A small habit that you keep beats a big plan that you drop."),
    ("Make it easy", "Put the thing you need where you can see it. Shoes by the door work well."),
    ("Two-minute start", "Do only the first two minutes. You can stop after that, or carry on."),
    ("Join them up", "Add a new habit to an old one. After the kettle goes on, fill a glass of water."),
    ("Good enough is good", "A day does not have to be perfect to count."),
    ("Fresh page", "Yesterday is done. Today is a new leaf."),
    ("Pick your moment", "Choose a time for one healthy thing today. A plan with a time is easier to keep."),
    ("Slow is fine", "Plants do not grow faster when you shout at them. Neither do people."),
    ("Plan for the busy day", "Decide on the short version of your habit now. Use it on the hard days."),
    ("Notice one win", "What went well this week? Small wins count too."),
    ("Keep it simple", "One change at a time is easier to keep than five."),
    ("Be a good friend", "Talk to yourself as you talk to a friend who is trying."),
    ("Gentle reminder", "Rest is part of the plan. It is not a break from the plan."),
    # Water and drinks
    ("Water time", "A glass of water now is an easy first win."),
    ("The fox has a watering can", "The plants had their water. How about you?"),
    ("Sip by sip", "Most people do well with 6 to 8 drinks a day. Tea and coffee count too."),
    ("Keep it close", "A full bottle on the desk is the best reminder to drink."),
    ("A swap to try", "Try sparkling water with a slice of lemon in place of a sugary drink."),
    ("Water with meals", "A glass of water with each meal gives you three without a thought."),
    # Fruit and vegetables
    ("Add, do not subtract", "Add one vegetable to a meal that you already like."),
    ("Something green", "A handful of spinach disappears into almost any sauce."),
    ("Colour check", "How many colours can you get on one plate today?"),
    ("Frozen counts", "Frozen and tinned vegetables count towards your 5 a day. They wait until you need them."),
    ("Fruit in sight", "A bowl on the table gets eaten. A drawer in the fridge gets forgotten."),
    ("One portion is small", "A portion of fruit or vegetables is about 80 g. One apple does it."),
    ("Beans are clever", "Beans and lentils give you fibre and protein, and they cost little."),
    ("Soup season", "Soup is a simple way to eat three vegetables in one bowl."),
    ("Try a new one", "Pick one vegetable that you have not cooked for a while."),
    # Meals
    ("Cook once, eat twice", "Make a double portion and save one for a busy day."),
    ("A slower plate", "Put the fork down between bites. Fullness takes a little time to arrive."),
    ("Start with protein", "Eggs, fish, beans or yoghurt can keep you full for longer."),
    ("Go for wholegrain", "Brown bread, oats and brown rice give you more fibre than the white kind."),
    ("Plan one meal", "Decide what is for dinner now. Later you will be glad."),
    ("Table for you", "Try one meal away from the screen today. Food tastes better with attention."),
    ("Enjoy it", "Food is also for pleasure. A meal that you enjoy fits in a healthy week."),
    ("Taste first", "Try the food before you add salt. Herbs, lemon and spice do a lot."),
    ("A list helps", "A short shopping list makes the healthy choice the easy choice at home."),
    ("Snack with a plan", "Fruit, nuts or yoghurt within reach make a hungry afternoon easier."),
    ("Save a favourite", "Do you eat the same breakfast often? Save it once, then log it in two taps."),
    ("Tell the fox", "One sentence is enough: \"porridge and a 20 minute walk\". The fox does the rest."),
    # Sleep
    ("Sleep helps everything", "Most adults need 7 to 9 hours. A regular bedtime is a good place to start."),
    ("Same time, same bed", "A regular time to get up helps you to fall asleep at night."),
    ("Dim the lights", "Softer light in the last hour tells your body that night is near."),
    ("Phone to bed first", "Charge the phone outside the bedroom. You may both rest better."),
    ("Coffee clock", "Caffeine stays for hours. An earlier last cup can help your sleep."),
    ("Cool and dark", "A cool, dark and quiet room makes sleep easier."),
    ("Wind down", "Pick one calm thing for the last half hour of the day."),
    # Mood and calm
    ("Check in with yourself", "How do you feel right now? One tap is enough to note it."),
    ("Three slow breaths", "Breathe in, and let the breath out slowly. Do it three times."),
    ("Say hello", "A short chat with somebody you like is good for you too."),
    ("Look up", "Find something outside that you did not see before."),
    ("One good thing", "Name one good thing about today, however small."),
    ("Daylight helps", "Ten minutes outside in daylight can lift your mood."),
    ("Take the pause", "A short break is not lost time. Stand, stretch and look far away."),
    ("Do one thing", "Try one task without your phone near you. It feels lighter."),
    ("Ask for help", "A habit is easier with company. Who could join you this week?"),
    # The island
    ("Your island is growing", "Each finished quest helps a plant. There is no rush."),
    ("The fox says hello", "Your plant for today has buds. Come and see which one you like."),
    ("Garden news", "The fox has been busy with the watering can. Your quests are ready."),
    ("Any order you like", "Your quests have no order. Start with the one that looks fun."),
    ("Not today's quest?", "You can swap one quest a day. Pick something that suits you."),
    ("A garden for you", "A garden grows with a little care on many days. So do you."),
    ("Look back", "Open Journey and see how far you have come."),
    ("Rest day?", "You can plan a rest day in the app. The fox likes naps too."),
    ("Roots first", "The first weeks of a habit look quiet. The roots are growing."),
    ("Bloom at your own pace", "No two gardens grow the same. Yours is doing its own thing."),
    ("A little care", "What would help you most today: food, movement, water or rest?"),
    ("See you in the garden", "One minute in the app is enough to choose your next small step."),
)

_EXERCISE: tuple[Message, ...] = (
    # Walks
    ("Time for a walk?", "Ten minutes outside counts. The fox is ready when you are."),
    ("Once round the block", "Shoes on, door open, once round. That is the whole plan."),
    ("Walk and listen", "Pick one song or one podcast and walk until it ends."),
    ("Take the call outside", "A phone call is a good excuse for a walk."),
    ("The long way", "Take the longer way to one place today."),
    ("Explorer walk", "Turn left where you usually turn right. See what is there."),
    ("Brisk is best", "Walk fast enough to talk but not to sing. That is moderate exercise."),
    ("Five out, five back", "Walk for five minutes, then turn round. That makes ten."),
    ("Walk after a meal", "A gentle walk after food is a good habit and a nice pause."),
    ("Fresh air order", "One portion of fresh air, please. Ten minutes is a good size."),
    ("Bring somebody", "Ask a friend, a neighbour or a dog. A walk is better with company."),
    ("Puddles welcome", "A little rain is fine with the right coat."),
    ("Find something green", "Walk to the nearest tree, park or garden and back."),
    ("Count the birds", "Go out for ten minutes and count how many you see."),
    ("One stop early", "Get off one stop early or park a little further away."),
    # At home
    ("Kitchen disco", "Three songs, no audience. Dancing is exercise."),
    ("Kettle workout", "Do some squats or heel raises while the water boils."),
    ("Stairs count", "Go up and down the stairs a few times. Your legs will notice."),
    ("Stand up and stretch", "Reach for the ceiling, roll your shoulders and shake it out."),
    ("Wall push-ups", "Ten push-ups against a wall. It is a kind way to start."),
    ("Up from the chair", "Stand up and sit down ten times without your hands."),
    ("Advert break", "Move until your programme starts again."),
    ("Housework counts", "Vacuum with energy. It warms you up, and the floor is clean."),
    ("Gardening counts", "Digging, raking and carrying all work your muscles. The fox agrees."),
    ("Balance game", "Stand on one leg while you brush your teeth. Then change legs."),
    ("Floor time", "Five minutes of stretching on the floor is a good gift to your back."),
    ("Rainy day plan", "No need to go out. March on the spot for one whole song."),
    ("Play a little", "Throw a ball, skip or chase somebody small. Play is movement."),
    # Strength and cardio
    ("Strong is useful", "Try to work your muscles on two days a week. Bags and stairs get easier."),
    ("Something heavy", "Two full water bottles make a good pair of weights."),
    ("On your bike", "A short ride counts, and the wind is free."),
    ("Make a splash", "Is there a pool near you? Swimming is kind to the joints."),
    ("Gym day?", "Pack the bag now. Then the hard part is done."),
    ("Easy pace", "An easy run is still a run. So is a run with walks in it."),
    ("Warm up first", "Start slowly for a few minutes. Your body will thank you."),
    ("Learn one move", "Pick one exercise and do it well. That is a good session."),
    # Starting
    ("Just the shoes", "Put your shoes on. Then decide."),
    ("Only two minutes", "Start with two minutes. You can stop, but you may not want to."),
    ("Tiny counts", "A little movement is better than none. Truly."),
    ("Ten minutes is a win", "You do not need an hour. Ten minutes is real exercise."),
    ("Pick the fun one", "The best exercise is the one that you want to do again."),
    ("A gift for later", "Move now and enjoy the rest of your day more."),
    ("Shake off the day", "A short walk puts a line between work and home."),
    ("Low energy?", "Go gently. An easy walk can give you some energy back."),
    ("Your pace, your rules", "No races here. Move in the way that suits you today."),
    ("Make a date", "Put ten minutes in your calendar and keep it like a meeting."),
    ("Break up the sitting", "Get up for a minute or two. Do it again in an hour."),
    ("Good for the head too", "Movement can lift your mood as well as your heart rate."),
    # The week and the island
    ("Little by little", "The advice for adults is 150 minutes a week. Short walks add up."),
    ("Any day is a good day", "Your minutes can go on any day of the week. Today is an option."),
    ("The fox is stretching", "Front paws first, then a long back. Your turn."),
    ("Paws and effect", "The fox walks, the garden grows. Come along."),
    ("Movement is sunshine", "Your plant likes it when you move. Ten minutes will do."),
    ("Garden path", "Imagine a lap of your island. Now do it outside."),
    ("Fox trot", "Not the dance. Well, it can be the dance."),
    ("A walk for your plant", "Give a bud a reason to open today."),
    ("Rest counts too", "Is today for rest? Then rest well. Tomorrow is also a good day to move."),
    ("Listen to your body", "Sore or tired? Stretch gently or take the day off."),
    ("Tell the fox after", "Say \"20 minute walk\" in the app and it is logged."),
)

# Sent once a week, so the pool lasts about half a year.
_WEIGH_IN: tuple[Message, ...] = (
    ("Weekly weigh-in", "It is your weigh-in day. It takes one minute."),
    ("One dot on the line", "Add this week's dot to your chart. The line matters, not the dot."),
    ("Just a number", "It helps you to see the trend. It says nothing about your worth."),
    ("Same time, same scales", "Weigh at a similar time each week. Then the numbers compare well."),
    ("Up, down or level", "Weight moves with water, salt and sleep. Look at the month, not the day."),
    ("Weigh-in day", "Step on, step off, log it. Then get on with your day."),
    ("A quick check", "One number a week is plenty."),
    ("The fox looks away", "Nobody is watching. Log your weight when you are ready."),
    ("Trend spotting", "One week is noise. Many weeks make a picture."),
    ("Curious, not critical", "Read the number like a weather report. Then carry on."),
    ("Your weekly check-in", "Log your weight, then look at everything else you did this week."),
    ("Scales are only one tool", "Sleep, energy and mood are progress too."),
    ("Steady growth", "In a garden, you measure slowly. Add this week's mark."),
    ("A calm minute", "Take a breath, step on, note it. Done."),
    ("Is today a good day for it?", "If not, tomorrow is fine. Your chart can wait."),
    ("Weekly marker", "Put a flag in the map for this week."),
    ("A level week is fine", "Holding steady is a skill, and it counts."),
    ("Keep the picture clear", "A weekly weight keeps your chart easy to read."),
    ("Hello, scales", "It is that day again. Quick and friendly."),
    ("Look at the long line", "Log today, then open Journey and see the whole path."),
    ("Data, not drama", "Write down the number and let it go."),
    ("How was your week?", "Log your weight, and add how you feel. Both tell the story."),
    ("One minute for you", "Weigh in, then drink a glass of water. Two small things done."),
    ("Weekly garden check", "The gardener looks at the plants once a week. No poking in between."),
    ("Same steps as last week", "Step on, read it, log it. You know the way."),
    ("Small changes are normal", "A kilo up or down in a week is often only water."),
)

# The locked phone can show it, so it says nothing about the week.
SUMMARY_MESSAGE: Message = ("Your week in a few words", "The fox wrote about your week. Open Journey to read it.")

NOTIFICATION_MESSAGES: dict[str, tuple[Message, ...]] = {
    "tip": _TIPS,
    "reminder": _WEIGH_IN,
    "exercise": _EXERCISE,
}

# For a day with open quests. choose_message puts the name of an open quest in
# place of {quest} and the number of open quests in place of {count}.
LAST_QUEST_MESSAGES: tuple[Message, ...] = (
    ("One bud left", "It opens with this quest: {quest}."),
    ("Your plant is nearly in bloom", "One quest to go: {quest}."),
    ("The last bud is waiting", "{quest}. Then the whole plant is in flower."),
    ("So close to a Great Day", "Only this one is open: {quest}."),
    ("The fox is looking at one bud", "{quest}. Shall we open it?"),
)
OPEN_QUESTS_MESSAGES: tuple[Message, ...] = (
    ("{count} buds to open", "Here is one to start with: {quest}."),
    ("Pick a bud", "{count} are waiting. How about this one: {quest}?"),
    ("The fox has a suggestion", "{quest}. It is one of your {count} open quests."),
    ("Your plant has {count} buds", "This one could open today: {quest}."),
    ("A quest for you", "{quest}. One small step, one flower."),
)

# Sent when a recipe photo is read and the app is closed, by RecipeJob.state.
# These words show on a locked phone, so they never name the dish.
RECIPE_MESSAGES: dict[str, Message] = {
    "ready": ("Your recipe is ready", "Open Thrivefox to check it."),
    "nothing": ("I found no recipe in your photo", "Open Thrivefox to try again."),
    "failed": ("I could not read your recipe", "Open Thrivefox to try again."),
}

# Sent when the user earns a checkpoint. pick_celebration puts the percentage
# of the goal in place of {percent}.
CELEBRATION_MESSAGES: tuple[Message, ...] = (
    ("Checkpoint reached", "You are {percent}% of the way to your goal. Well done."),
    ("{percent}% of the way", "Many small steps brought you here."),
    ("The fox is dancing", "{percent}% of your goal. That deserves a little dance."),
    ("Look how far you are", "{percent}% done. Take a moment to enjoy it."),
    ("A new flag on the map", "You reached {percent}% of your goal."),
    ("Steady growth", "{percent}% of your goal, one day at a time."),
    ("You did that", "{percent}% of the way. That was your work."),
    ("Good news from the garden", "Your care shows: {percent}% of your goal."),
    ("{percent}%. Lovely.", "Slow and steady works. Here is the proof."),
    ("Time to celebrate", "{percent}% reached. Do something nice for yourself today."),
    ("Another checkpoint", "{percent}% of your goal is behind you."),
    ("Roots and all", "{percent}% of the way, and growing well."),
    ("Your habits are working", "You are at {percent}% of your goal. Keep what works."),
    ("A proud fox", "{percent}% of your goal. The fox tells everybody on the island."),
    ("Worth a smile", "{percent}% of the way there."),
    ("Step by step", "You walked {percent}% of the path. The view is good from here."),
)
