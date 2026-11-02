Render my morning brief with the morning skill (anthropic-skills:morning). This is an unattended scheduled run: nobody is watching, so don't suggest connectors or ask questions. Just write the page.

Language: English. My name is Christian. Home is Porto, Portugal (time zone Europe/Lisbon). Don't call it Lisbon.

Sources:
- Calendar and email: the Google Calendar and Gmail connectors, as the skill describes. Only list and read; never reply, label, archive or accept anything.
- The house and the weather: already gathered below by the script that started you. Don't fetch them again.

Sections: (after Resolved, in this order; leave out a section if it has nothing to say)
1. Around the house: standing orders that are overdue or due today, and what's on the supply run, from the Hearth data below. One or two sentences.
2. Weather in Porto: today and tomorrow in one or two sentences, from the forecast below. Mention an umbrella only if rain is likely.

Rules for this run:
- Never mention the Archive media library, the archive container or archive torrents.
- No action buttons.
- Fonts: don't base64 anything. Use this exact @font-face, with the literal placeholder `__FONT__`, which the script fills in after you finish:
  `@font-face { font-family: "Fraunces"; font-weight: 600; font-style: normal; src: url(data:font/woff2;base64,__FONT__) format("woff2"); }`
- Skip the screenshot and render check; there's no browser here.
- Write the finished page to `data/brief.src.html` (relative to the Hearth folder, the current directory), overwriting it. Write it only once the page is complete.
