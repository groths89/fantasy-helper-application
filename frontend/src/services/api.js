import axios from 'axios';
import { API_ORIGIN } from '../config';

const API_BASE_URL = `${API_ORIGIN}/api/v1`;

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

export const getRankings = async (scoring = 'h2h', { pageParam = 0, limit = 100 } = {}) => {
  try {
    const response = await apiClient.get('/draft/rankings', { 
      params: { scoring, skip: pageParam * limit, limit } 
    });
    return response.data;
  } catch (error) {
    console.error('Error fetching rankings:', error);
    throw error;
  }
};

export const getPlayerValue = async (stats) => {
  try {
    const response = await apiClient.get('/draft/player-value', { params: stats });
    return response.data;
  } catch (error) {
    console.error('Error fetching player value:', error);
    throw error;
  }
};

export const uploadProjections = async (file, playerType) => {
  const formData = new FormData();
  formData.append('file', file);

  try {
    // The URL now includes the playerType parameter and is relative to the apiClient baseURL
    const response = await apiClient.post(`/projections/upload/${playerType}`, formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  } catch (error) {
    console.error('Error uploading projections:', error);
    throw error;
  }
};

export const getAntiTiltMetrics = async (playerId) => {
  try {
    const response = await apiClient.get(`/players/${playerId}/anti-tilt`);
    const data = response.data;
    
    // Normalize keys to ensure the frontend component always finds the stats
    return {
      ...data,
      xwOBA: data.xwOBA ?? data.xwoba ?? 0,
      wOBA: data.wOBA ?? data.woba ?? 0,
      xBA: data.xBA ?? data.xba ?? 0,
      avg: data.avg ?? 0,
      luck_delta: data.luck_delta ?? 0,
      patience_score: data.patience_score ?? 50,
      recommendation: data.recommendation || 'HOLD'
    };
  } catch (error) {
    console.error(`Error fetching anti-tilt metrics for player ${playerId}:`, error);
    if (error.response && error.response.status === 404) {
      return {
        player_id: playerId,
        xwOBA: 0,
        wOBA: 0,
        xBA: 0,
        avg: 0,
        patience_score: 50,
        luck_delta: 0.0,
        recommendation: 'Insufficient Data'
      };
    }
    throw error;
  }
};

export const getAIRecommendations = async (draftState) => {
  try {
    const response = await apiClient.post('/draft/recommendations', draftState);
    return response.data;
  } catch (error) {
    console.error('Error fetching AI recommendations:', error);
    // Return a default error message so the UI doesn't break
    return [{ type: 'alert', message: 'Could not fetch AI recommendations from the server.' }];
  }
};

export const getDashboardData = async () => {
  try {
    const response = await apiClient.get('/dashboard');
    return response.data;
  } catch (error) {
    console.error('Error fetching dashboard data:', error);
    throw error;
  }
};

export const getLeagueTransactions = async (count = 50, offset = 0) => {
  try {
    const response = await apiClient.get('/league/transactions', { params: { count, offset } });
    return response.data;
  } catch (error) {
    console.error('Error fetching transactions:', error);
    throw error;
  }
};

export const getMatchupDetails = async () => {
  try {
    const response = await apiClient.get('/matchup/details');
    return response.data;
  } catch (error) {
    console.error('Error fetching matchup details:', error);
    throw error;
  }
};

export const getMLBScores = async () => {
  try {
    const response = await apiClient.get('/mlb/scores');
    return response.data;
  } catch (error) {
    console.error('Error fetching MLB scores:', error);
    return [];
  }
};

// --- Weekly planner, alerts and settings ---

export const getPlan = async () => (await apiClient.get('/planner')).data;

export const getWaivers = async () => (await apiClient.get('/planner/waivers')).data;

export const getScoringSettings = async () => (await apiClient.get('/settings/scoring')).data;

export const saveScoringSettings = async (settings) =>
  (await apiClient.post('/settings/scoring', settings)).data;

export const syncScoringFromYahoo = async () => (await apiClient.post('/settings/scoring/sync')).data;

export const getAlertStatus = async () => (await apiClient.get('/alerts')).data;

export const sendTestAlert = async () => (await apiClient.post('/alerts/test')).data;

// The checker's routes sit at the API root, outside /api/v1
const botRoute = (path) => ({ baseURL: API_ORIGIN, url: path });

export const getBotLogs = async (limit = 50) =>
  (await apiClient.request({ ...botRoute('/bot/logs'), params: { limit } })).data;

export const runLineupCheck = async () =>
  (await apiClient.request({ ...botRoute('/bot/run'), method: 'post' })).data;

// The server's own explanation when there is one, otherwise the fallback
export const errorMessage = (error, fallback) =>
  typeof error.response?.data?.detail === 'string' ? error.response.data.detail : fallback;
