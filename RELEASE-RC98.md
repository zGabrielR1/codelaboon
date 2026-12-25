# Codelaboon 1.0.0-rc.98

## Chat websites

Each provider was tried on its real site, signed out, in a throwaway profile.

- **GLM:** a slider puzzle after sending is now reported as a verification check. It was read as the reply until the request timed out.
- **ChatGPT:** a verification page is recognised when its title is translated.
- **DeepSeek:** a blocked page is reported as blocked, not as a missing sign-in.
- **Kimi:** a sign-in box opened by sending is reported as not signed in, without retyping for 45 seconds.
- A page that navigates right after the first message no longer fails the request.
- On sites read without their own selectors, a reply that quotes your message is no longer dropped.

Codelaboon does not solve verification checks or work around blocks. Run with `CODELABOON_BROWSER_HEADLESS=0` to answer them yourself.

## Not verified

- Only Gemini answered signed out. ChatGPT, GLM, Kimi and DeepSeek were not tried with a signed-in account.
- A real free model assigned three mission steps in a row. The coding engine doing the work was a stand-in.
