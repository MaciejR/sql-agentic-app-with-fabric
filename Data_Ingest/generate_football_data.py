import random
from datetime import datetime, timedelta
import json

# Premier League teams
teams = [
    "Arsenal", "Aston Villa", "Brighton", "Burnley", "Chelsea",
    "Crystal Palace", "Everton", "Fulham", "Leeds United", "Leicester City",
    "Liverpool", "Manchester City", "Manchester Utd", "Newcastle Utd", "Sheffield Utd",
    "Southampton", "Tottenham", "West Brom", "West Ham", "Wolves"
]

# Player positions
positions = ["GK", "DEF", "MID", "FWD"]

# Common first and last names for generating player names
first_names = [
    "James", "John", "Robert", "Michael", "David", "William", "Richard", "Joseph",
    "Thomas", "Charles", "Daniel", "Matthew", "Anthony", "Mark", "Paul", "Steven",
    "Andrew", "Joshua", "Kenneth", "Kevin", "Brian", "George", "Edward", "Ronald",
    "Timothy", "Jason", "Jeffrey", "Ryan", "Jacob", "Gary", "Nicholas", "Eric",
    "Stephen", "Jonathan", "Larry", "Justin", "Scott", "Brandon", "Benjamin", "Samuel",
    "Mohamed", "Ahmed", "Ali", "Hassan", "Ibrahim", "Omar", "Youssef", "Abdullah",
    "Luis", "Carlos", "Juan", "Jose", "Miguel", "Pedro", "Diego", "Fernando",
    "Marco", "Luca", "Alessandro", "Andrea", "Matteo", "Simone", "Francesco", "Lorenzo"
]

last_names = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Thompson", "White",
    "Harris", "Clark", "Lewis", "Robinson", "Walker", "Young", "Allen", "King",
    "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green", "Adams",
    "Santos", "Silva", "Pereira", "Costa", "Alves", "Ferreira", "Rodrigues", "Oliveira",
    "Rossi", "Russo", "Romano", "Colombo", "Ricci", "Marino", "Greco", "Bruno",
    "Hassan", "Ahmed", "Khan", "Ali", "Ibrahim", "Mohamed", "Abdullah", "Rahman"
]

# Transfer types/categories
transfer_categories = ["Transfer In", "Transfer Out", "Loan In", "Loan Out", "Contract Extension"]
match_event_types = ["Goal", "Assist", "Yellow Card", "Red Card", "Penalty", "Own Goal"]

def generate_teams_sql():
    """Generate SQL for teams table (replacing users)"""
    sql = "-- Insert data into the 'users' table (Teams)\n"
    sql += "INSERT INTO users (id, name, email, created_at) VALUES\n"

    team_data = []
    for i, team in enumerate(teams, 1):
        team_id = f"team_{i}"
        email = f"{team.lower().replace(' ', '_')}@premierleague.com"
        created_at = "2024-01-01T00:00:00.000Z"
        team_data.append(f"('{team_id}', '{team}', '{email}', '{created_at}')")

    sql += ",\n".join(team_data) + ";\n\n"
    return sql

def generate_players_sql():
    """Generate SQL for players table (replacing accounts)"""
    sql = "-- Insert data into the 'accounts' table (Players)\n"
    sql += "INSERT INTO accounts (id, user_id, account_number, account_type, balance, name, created_at) VALUES\n"

    player_data = []
    player_id_counter = 1

    for team_idx, team in enumerate(teams, 1):
        team_id = f"team_{team_idx}"
        # Generate 15-20 players per team
        num_players = random.randint(15, 20)

        for _ in range(num_players):
            player_id = f"player_{player_id_counter}"
            player_number = str(random.randint(1, 99))
            position = random.choice(positions)

            # Generate player name
            first_name = random.choice(first_names)
            last_name = random.choice(last_names)
            player_name = f"{first_name} {last_name}"

            # Market value (balance) - in millions
            if position == "GK":
                market_value = round(random.uniform(5, 50), 2)
            elif position == "DEF":
                market_value = round(random.uniform(10, 80), 2)
            elif position == "MID":
                market_value = round(random.uniform(15, 120), 2)
            else:  # FWD
                market_value = round(random.uniform(20, 150), 2)

            created_at = "2024-01-01T00:00:00.000Z"

            player_data.append(
                f"('{player_id}', '{team_id}', '{player_number}', '{position}', "
                f"{market_value}, '{player_name}', '{created_at}')"
            )
            player_id_counter += 1

    sql += ",\n".join(player_data) + ";\n\n"
    return sql, player_id_counter

def generate_transfers_sql(total_players):
    """Generate SQL for transfers table (replacing transactions)"""
    sql = "-- Insert data into the 'transactions' table (Transfers & Match Events)\n"
    sql += "INSERT INTO transactions (id, from_account_id, to_account_id, amount, type, description, category, status, created_at) VALUES\n"

    transfer_data = []
    transfer_id_counter = 1

    # Generate player transfers
    num_transfers = random.randint(50, 100)
    for _ in range(num_transfers):
        transfer_id = f"txn_{transfer_id_counter}"

        # Random player and teams
        from_player_id = f"player_{random.randint(1, total_players-1)}"
        to_team_idx = random.randint(1, len(teams))

        # Transfer fee in millions
        transfer_fee = round(random.uniform(5, 100), 2)

        # Transfer type
        transfer_type = random.choice(["Transfer", "Loan"])
        category = "Transfer In" if random.random() > 0.5 else "Transfer Out"

        # Date in 2024
        days_ago = random.randint(1, 365)
        transfer_date = (datetime(2024, 1, 1) + timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"

        from_team = teams[random.randint(0, len(teams)-1)]
        to_team = teams[to_team_idx-1]
        description = f"{transfer_type} from {from_team} to {to_team}"

        transfer_data.append(
            f"('{transfer_id}', '{from_player_id}', NULL, {transfer_fee}, '{transfer_type.lower()}', "
            f"'{description}', '{category}', 'completed', '{transfer_date}')"
        )
        transfer_id_counter += 1

    # Generate match events (goals, assists, cards)
    num_events = random.randint(200, 300)
    for _ in range(num_events):
        transfer_id = f"txn_{transfer_id_counter}"

        player_id = f"player_{random.randint(1, total_players-1)}"
        event_type = random.choice(match_event_types)

        # Points/stats
        if event_type == "Goal":
            points = 1.0
        elif event_type == "Assist":
            points = 1.0
        elif event_type in ["Yellow Card", "Red Card"]:
            points = 0.0
        else:
            points = round(random.uniform(0, 2), 1)

        # Date in 2024
        days_ago = random.randint(1, 300)
        event_date = (datetime(2024, 1, 1) + timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"

        opponent = teams[random.randint(0, len(teams)-1)]
        description = f"{event_type} vs {opponent}"

        transfer_data.append(
            f"('{transfer_id}', '{player_id}', NULL, {points}, 'match_event', "
            f"'{description}', '{event_type}', 'completed', '{event_date}')"
        )
        transfer_id_counter += 1

    sql += ",\n".join(transfer_data) + ";\n\n"
    return sql

def generate_football_sql():
    """Generate complete SQL file for football data"""
    sql = "-- Football Data Ingestion Script\n"
    sql += "-- Generated: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n\n"

    sql += generate_teams_sql()
    players_sql, total_players = generate_players_sql()
    sql += players_sql
    sql += generate_transfers_sql(total_players)

    return sql

if __name__ == "__main__":
    sql_content = generate_football_sql()

    # Save to file
    output_file = "/home/user/sql-agentic-app-with-fabric/Data_Ingest/ingest_football_data.sql"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(sql_content)

    print(f"Football data SQL generated successfully!")
    print(f"Output file: {output_file}")
    print(f"\nSummary:")
    print(f"- Teams: {len(teams)}")
    print(f"- Estimated players: ~350")
    print(f"- Transfers & events: ~350")
