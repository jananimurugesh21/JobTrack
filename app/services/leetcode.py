import requests


LEETCODE_GRAPHQL_URL = 'https://leetcode.com/graphql'


def fetch_leetcode_stats(username):
    """Fetch LeetCode user stats via public GraphQL API."""
    if not username:
        return None

    query = """
    query getUserProfile($username: String!) {
        matchedUser(username: $username) {
            username
            profile {
                ranking
                reputation
            }
            submitStatsGlobal {
                acSubmissionNum {
                    difficulty
                    count
                }
            }
            userCalendar {
                submissionCalendar
            }
        }
    }
    """

    try:
        response = requests.post(
            LEETCODE_GRAPHQL_URL,
            json={
                'query': query,
                'variables': {'username': username},
            },
            headers={
                'Content-Type': 'application/json',
                'Referer': 'https://leetcode.com',
            },
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()

        user = data.get('data', {}).get('matchedUser')
        if not user:
            return None

        # Parse submission stats
        submissions = user.get('submitStatsGlobal', {}).get('acSubmissionNum', [])
        stats = {
            'username': user.get('username', username),
            'ranking': user.get('profile', {}).get('ranking', 0),
            'total': 0,
            'easy': 0,
            'medium': 0,
            'hard': 0,
            'submission_calendar': user.get('userCalendar', {}).get('submissionCalendar', '{}'),
        }

        for sub in submissions:
            difficulty = sub.get('difficulty', '').lower()
            count = sub.get('count', 0)
            if difficulty == 'all':
                stats['total'] = count
            elif difficulty == 'easy':
                stats['easy'] = count
            elif difficulty == 'medium':
                stats['medium'] = count
            elif difficulty == 'hard':
                stats['hard'] = count

        return stats

    except Exception as e:
        print(f'LeetCode API error: {e}')
        return None
