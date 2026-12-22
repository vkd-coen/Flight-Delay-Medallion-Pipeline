-- How does weather at the origin airport affect departure delays?
SELECT
    w.condition                                          AS weather,
    COUNT(*)                                             AS flights,
    ROUND(AVG(f.dep_delay_min), 1)                       AS avg_dep_delay_min,
    ROUND(100.0 * AVG(CAST(f.is_dep_delayed_15 AS INT)), 1) AS pct_delayed_15min,
    ROUND(100.0 * AVG(CAST(f.cancelled AS INT)), 1)      AS pct_cancelled
FROM fact_flight f
JOIN dim_weather_condition w USING (weather_condition_key)
GROUP BY w.condition
ORDER BY pct_delayed_15min DESC;
