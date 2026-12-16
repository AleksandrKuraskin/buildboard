# Goal of the project

This project is created to connect people interested in building and sharing their pc builds with others, asking questions about different PC parts and giving advices to newbies in that field.

# General functionalities

## Users

- Users can perform basic CRUD operations on their account.
- Users can create their accounts and log in, gaining access to their builds, posts and profile.
- Users can gain XP by being active on the page and get flares and profile customization features based on their level.
- Users can create posts / threads, comments and publish their builds with specs and images.
- Users can view builds published by other users, rate them and add comments / reviews.
- Users can get commission on parts bought via the referal link on the build specs page.
- Users can compare different parts based on their reviews, AI analysis and general stats.
- Users can use calculator to find the best build for given budget or adjust budget to given needs.

## Parts Fetch Agent

- Agent performs a fetch of most popular polish retailors (xkom, morele, rtvagd, mediamarkt, mediaexpert) to get current prices on all the available pc parts, as well as gathering information about all of them.
- Agent runs regularly in equal intervals of time to ensure up-to-date updates of prises.

## Reflink Agent

- Agent tracks all the fetched parts saved in database and generates a reflink for every new entrance.
- Agent sends a request to a reflink creation website (such as salesmasters) and generates a referal link which is going to be used to redirect users to the shop page.
- Agent filters outdated links, making sure all the parts have a valid reflink.

## Filtration Agent

- Agent filters all new content on the website, disallowing unrelated topics, aggressive or vulgar language, abusive speech, political or religious posts and actually any texts that could harm the healthy state of this community.
- Agent flags filtered posts for further analysis

## Moderation Agent

- Agent performs moderative actions on posts and users.
- Agent can ban or unban a user.
- Agent can delete or restore any flagged content on the website.

## Notification Agent

- Agent sends notifications to users about new posts, new comments on their posts, new rating and any other notifications user would like to recieve.

## Calculator Agent

- Agent used to propose an optimal build based on user requirements.
- Agent can access database to extract current market data.
- Agent can access database records regarding parts benchmarks.

# What should be present on the page

- User profile;
- Forums;
- Calculator;
- Builds list / grid table;
- Parts public database (prices, specs, where to buy)
- Leaderboards
