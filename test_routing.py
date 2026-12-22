import unittest

from routing import classify


class RoutingTests(unittest.TestCase):
    def check_cases(self, expected, *messages):
        for message in messages:
            with self.subTest(text=message):
                self.assertEqual(classify(message), expected)

    def test_stop(self):
        self.check_cases("stop", "STOP!", "STOP, call me", "Opt-out please", "Unsubscribe, call me",
                         "Don't contact me", "मैसेज बंद करो।", "Call mat karo", "बंद")

    def test_human(self):
        self.check_cases("human", "Call me, I need a manager", "इंसान से बात करनी है",
                         "Not resolved", "Is it fixed?", "आज कॉल नहीं चाहिए", "I need this fixed",
                         "Don't stop", "बंद मत करो", "Urgent!", "What is my call status?", "")

    def test_urgent(self):
        self.check_cases("urgent", "Call me today!", "Aaj call karo", "अभी कॉल करें।",
                         "Please call me today about my enquiry. WhatsApp reminders are OK.")

    def test_delivery_context(self):
        self.check_cases("delivery_dispute", "Parcel marked attempted, but nobody came. Call me today.",
                         "Delivery attempted dikha raha hai, par koi nahi aaya.",
                         "पार्सल की डिलीवरी के लिए कोई नहीं आया।", "Courier didn't visit")
        self.check_cases("stop", "STOP, nobody came for delivery")
        self.check_cases("human", "Nobody came to the meeting")
        self.check_cases("callback", "Call me about delivery")

    def test_standard(self):
        self.check_cases("callback", "Call me tomorrow", "I need a callback", "kal call karo",
                         "कृपया फोन करें")

    def test_resolved(self):
        self.check_cases("resolved", "Resolved, thanks", "Issue solve ho gaya", "हल हो गया।")
