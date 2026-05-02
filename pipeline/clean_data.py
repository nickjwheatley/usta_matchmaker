import pandas as pd
import numpy as np
import re
import datetime as dt


def get_line_type(x):
    if pd.isna(x):
        return np.nan
    if 'S' in x:
        return 'Singles'
    else:
        return 'Doubles'


def get_score_diff(x):
    x = x.replace('CO ', '').strip()

    tie_break_scores = re.findall(r"[\(\[](\d+-\d+)[\)\]]", x)
    x = re.sub(r"[\(\[]\d+-\d+[\)\]]", "", x).strip()  # Remove tie-break scores
    sets = x.split(' ')

    team1_games = 0
    team2_games = 0

    for s in sets:
        games = s.split('-')
        team1_games += int(games[0])
        team2_games += int(games[1])

    tie_breaks = 0

    if tie_break_scores:
        for tb in tie_break_scores:
            scores = tb.split('-')
            if int(scores[0]) > int(scores[1]):
                tie_breaks += 1
            else:
                tie_breaks -= 1

    games_diff = team1_games - team2_games
    # game_outcome = 0

    return team1_games, team2_games, games_diff, tie_breaks


def clean_data(dfp, dfm, target_level=3.5, season='spring_2026'):
    patterns = ["WD\\.", "W0W0", "WOWO", "TM ", "RJ ", "RI ", "RET ", "DEF", "OA", "RC ",
                "GEPTA/DUARTE/TRILEVEL/3.5-4.5M", "W[1-9]", "D[1-9]", 'N/A']

    # Combine into one regex
    regex = '|'.join(patterns)

    # Keep rows that DO NOT match any pattern
    dfm = dfm[~dfm['score'].str.contains(regex, regex=True, na=False)].dropna(subset=['score'])

    dfm[['team1_games', 'team2_games', 'score_diff', 'tiebreak_tally']] = dfm.score.map(get_score_diff).tolist()
    dfm['match_won'] = dfm.outcome.apply(lambda x: 1 if x == 'W' else 0)

    # Get missing wtn data
    df_missing = pd.read_csv(f'assets/all_players_wtns_{str(target_level).replace('.','')}.csv').rename(columns={'missing_players': 'player_name'})
    df_missing.player_name = df_missing.player_name.str.upper()
    dfp_singles = df_missing[['player_name', 'usta_id', 'singles_wtn_rating']].rename(
        columns={'singles_wtn_rating': 'wtn'})
    dfp_doubles = df_missing[['player_name', 'usta_id', 'doubles_wtn_rating']].rename(
        columns={'doubles_wtn_rating': 'wtn'})

    dfp_singles['position_type'] = 'Singles'
    dfp_doubles['position_type'] = 'Doubles'

    wtns_missing = pd.concat([dfp_singles, dfp_doubles])

    dfp_singles = dfp[['player_name', 'usta_id', 'singles_wtn_rating']].rename(columns={'singles_wtn_rating': 'wtn'})
    dfp_doubles = dfp[['player_name', 'usta_id', 'doubles_wtn_rating']].rename(columns={'doubles_wtn_rating': 'wtn'})

    dfp_singles['position_type'] = 'Singles'
    dfp_doubles['position_type'] = 'Doubles'

    wtns = pd.concat([pd.concat([dfp_singles, dfp_doubles]), wtns_missing]).drop_duplicates()

    dfm2 = dfm.copy()

    dfm2['position_type'] = dfm2.position.map(get_line_type)

    # Add USTA ID
    # uaids = wtns[['player_name','usta_id']].drop_duplicates().rename(columns={'player_name','player','usta_id':'})

    iters = ['player', 'partner', 'opponent', 'opp_partner']
    for field in iters:
        dfm2 = dfm2.merge(
            wtns.rename(columns={'player_name': field, 'wtn': f'{field}_wtn', 'usta_id': f'{field}_uaid'}),
            on=[field, 'position_type'], how='left')

    dfm2['team_wtn'] = dfm2[['player_wtn', 'partner_wtn']].mean(axis=1)
    dfm2['opp_team_wtn'] = dfm2[['opponent_wtn', 'opp_partner_wtn']].mean(axis=1)
    dfm2['wtn_diff'] = dfm2.team_wtn - dfm2.opp_team_wtn

    # Add team name to player
    dfm2 = dfm2.merge(dfp[['player_name','team']].rename(columns={'player_name':'player'}), on='player', how='left')

    # Add Opponent team name to opponent
    dfm2 = dfm2.merge(dfp[['player_name', 'team']].rename(columns={'player_name': 'opponent', 'team':'opp_team'}),
                      on='opponent', how='left')

    # Drop duplicates
    dfm2 = dfm2.drop_duplicates(subset=['player', 'opponent', 'score', 'date'], keep='first')

    # Calculate Weighted Scores
    C = 10
    K = 10
    dfm2['s'] = dfm2.team1_games / (dfm2.team1_games + dfm2.team2_games)
    dfm2['e'] = dfm2.wtn_diff.apply(lambda x: 1 / (1 + 10 ** (x / C)) if not pd.isna(x) else np.nan)
    dfm2['p'] = dfm2.s - dfm2.e
    dfm2['m'] = np.log(1 + abs(dfm2.score_diff))
    dfm2['strength_index'] = dfm2.p * dfm2.m * K
    dfm2['match_rating'] = dfm2['team_wtn'] - dfm2['strength_index']

    # Add match type frequency

    match_types = ['1S', '2S', '1D', '2D', '3D']
    for t in match_types:
        dfm2[t] = dfm2.position.apply(lambda x: 1 if x == t else 0)

    df_agg = dfm2.groupby(['player', 'position_type']).agg({
        'match_won': 'sum',
        'match_number': 'count',
        'strength_index': 'mean'
    }).reset_index()

    df_pivot = df_agg.pivot(
        index='player',
        columns='position_type',
        values=['match_won', 'match_number', 'strength_index']
    )

    # Optional: flatten multi-level columns
    df_pivot.columns = [f"{val}_{col.lower()}" for val, col in df_pivot.columns]
    df_pivot = df_pivot.reset_index()
    df_pivot = df_pivot[
        ['player', 'match_won_singles', 'match_number_singles', 'match_won_doubles', 'match_number_doubles',
         'strength_index_singles', 'strength_index_doubles']]


    # Get position frequency over the last 6 months in target level
    freq_cutoff = pd.Timestamp.now() - pd.DateOffset(months=6)
    dfm2.date = pd.to_datetime(dfm2.date)
    df_freq = dfm2.loc[(dfm2.date >= freq_cutoff) & (dfm2.level == target_level),['player', '1S', '2S', '1D', '2D', '3D']].groupby(['player']).sum().reset_index()

    dfp1 = dfp.merge(df_pivot.rename(columns={'player': 'player_name'}), on='player_name', how='left')
    dfp1 = dfp1.merge(df_freq.rename(columns={'player': 'player_name'}), on='player_name', how='left')
    dfp1['n_league_matches'] = dfp1['1S'] + dfp1['2S'] + dfp1['1D'] + dfp1['2D'] + dfp1['3D']
    dfp1['true_wtn_singles'] = dfp1.singles_wtn_rating - dfp1.strength_index_singles
    dfp1['true_wtn_doubles'] = dfp1.doubles_wtn_rating - dfp1.strength_index_doubles



    # Change line frequency to percent
    # for t in match_types:
    #     dfp1[t] = dfp1[t] / dfp1.n_league_matches

    # dfp1.to_csv('assets/cleaned_player_data_2026_35.csv', index=False)
    #
    # dfm2.to_csv('assets/cleaned_all_match_histories_2026_35.csv', index=False)

    dfp1.to_csv(f'assets/cleaned_player_data_{season}_{str(target_level)}.csv', index=False)

    dfm2.to_csv(f'assets/cleaned_all_match_histories_{season}_{str(target_level)}.csv', index=False)
    return dfm2