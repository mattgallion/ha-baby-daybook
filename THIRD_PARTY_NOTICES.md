# Third-party notices

## baby-daybook-sdk

This integration does not include code from
[kamilio/baby-daybook-sdk](https://github.com/kamilio/baby-daybook-sdk), but
it relies on the protocol research published there. In particular:

- the Firebase project settings that identify the Baby Daybook Android app
  (API key, project ID, Android package name and signing-certificate SHA-1)
  and the need to send them as `X-Android-Package` / `X-Android-Cert` headers;
- the Firestore layout (`userData/…/createdBabies`, `acceptedInvites`,
  `babyData/babyUid_…/dailyActions`, `daTypes`, `groups`) and the meaning of
  activity fields such as `inProgress`, `pauseMillis`, `svt` and soft deletes;
- the list of built-in activity types and the default daytime range
  (07:00–20:00) used to split naps from night sleep.

baby-daybook-sdk is distributed under the MIT License:

```
MIT License

Copyright (c) Kamil Jopek

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Baby Daybook is a product of its respective owners. This project is not
affiliated with or endorsed by them.
