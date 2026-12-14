--check
SELECT COUNT(*) AS Fact_Rows FROM dbo.Fact_Inspection;
SELECT COUNT(*) AS Location_Rows FROM dbo.Dim_Location;
SELECT COUNT(*) AS Facility_Rows FROM dbo.Dim_Facility;
SELECT COUNT(*) AS Results_Rows FROM dbo.Dim_Result;
--kpis
SELECT 
    COUNT(f.Inspection_ID) AS Total_Inspections,
    COUNT(DISTINCT f.Dim_Facility_Facility_ID) AS Unique_Facilities,
    CAST(COUNT(f.Inspection_ID) * 1.0 / NULLIF(COUNT(DISTINCT f.Dim_Facility_Facility_ID), 0) AS DECIMAL(10,2)) AS Avg_Inspections_Per_Facility
FROM dbo.Fact_Inspection f;
SELECT 
    SUM(CASE WHEN r.Results IN ('Pass', 'Pass W/ Conditions') THEN 1 ELSE 0 END) AS Total_Passed,
    CAST(
        SUM(CASE WHEN r.Results IN ('Pass', 'Pass W/ Conditions') THEN 1 ELSE 0 END) * 100.0 
        / NULLIF(COUNT(f.Inspection_ID), 0) 
    AS DECIMAL(5,2)) AS Pass_Rate_Pct,
    SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) AS Total_Failed,
    CAST(
        SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) * 100.0 
        / NULLIF(COUNT(f.Inspection_ID), 0) 
    AS DECIMAL(5,2)) AS Fail_Rate_Pct
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Result r
    ON f.Result_ID = r.Result_ID;
    --inspection by results
SELECT 
    r.Results,
    COUNT(f.Inspection_ID) AS Total_Inspections
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Result r
    ON f.Result_ID = r.Result_ID
GROUP BY r.Results
ORDER BY Total_Inspections DESC;
-- Top 10 facility types by inspections
SELECT TOP 10
    fac.Facility_Type,
    COUNT(f.Inspection_ID) AS Total_Inspections,
    COUNT(DISTINCT fac.Facility_ID) AS Unique_Facilities
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Facility fac
    ON f.Dim_Facility_Facility_ID = fac.Facility_ID
WHERE fac.Facility_Type IS NOT NULL
GROUP BY fac.Facility_Type
ORDER BY Total_Inspections DESC;
-- Violations count by year
SELECT 
    YEAR(d.Inspection_Date) AS Inspection_Year,
    COUNT(CASE WHEN v.Violations <> 'No Violation Recorded' THEN 1 END) AS Total_Violations,
    COUNT(DISTINCT f.Inspection_ID) AS Total_Inspections,
    CAST(
        COUNT(CASE WHEN v.Violations <> 'No Violation Recorded' THEN 1 END) * 1.0
        / NULLIF(COUNT(DISTINCT f.Inspection_ID), 0)
    AS DECIMAL(5,2)) AS Avg_Violations_Per_Inspection
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Date d
    ON f.Inspection_Date_ID = d.Inspection_Date_ID
LEFT JOIN dbo.Dim_Violations v
    ON f.Inspection_ID = v.Inspection_ID
WHERE d.Inspection_Date IS NOT NULL
GROUP BY YEAR(d.Inspection_Date)
ORDER BY Inspection_Year;
-- Inspections and fail rate by risk level
SELECT 
    rk.Risk,
    COUNT(f.Inspection_ID) AS Total_Inspections,
    SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) AS Total_Failed,
    CAST(
        SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) * 100.0
        / NULLIF(COUNT(f.Inspection_ID), 0)
    AS DECIMAL(5,2)) AS Fail_Rate_Pct
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Risk rk
    ON f.Risk_ID = rk.Risk_ID
INNER JOIN dbo.Dim_Result r
    ON f.Result_ID = r.Result_ID
GROUP BY rk.Risk
ORDER BY Total_Inspections DESC;
    --facilities by pass and fail
SELECT 
    fac.Facility_Type,
    COUNT(f.Inspection_ID) AS Total_Inspections,
    SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) AS Total_Failed,
    CAST(
        SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) * 100.0
        / NULLIF(COUNT(f.Inspection_ID), 0)
    AS DECIMAL(5,2)) AS Fail_Rate_Pct
FROM dbo.Fact_Inspection f
INNER JOIN dbo.Dim_Facility fac
    ON f.Dim_Facility_Facility_ID = fac.Facility_ID
INNER JOIN dbo.Dim_Result r
    ON f.Result_ID = r.Result_ID
WHERE fac.Facility_Type IS NOT NULL
GROUP BY fac.Facility_Type
HAVING SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) > 0
ORDER BY Total_Failed DESC;
--year by failed rate
SELECT 
    Yearly_Data.Inspection_Year,
    Yearly_Data.Total_Inspections,
    Yearly_Data.Total_Failed,
    CAST(
        Yearly_Data.Total_Failed * 100.0 / NULLIF(Yearly_Data.Total_Inspections, 0)
    AS DECIMAL(5,2)) AS Fail_Rate_Pct
FROM (
    SELECT 
        YEAR(d.Inspection_Date) AS Inspection_Year,
        COUNT(f.Inspection_ID) AS Total_Inspections,
        SUM(CASE WHEN r.Results = 'Fail' THEN 1 ELSE 0 END) AS Total_Failed
    FROM dbo.Fact_Inspection f
    INNER JOIN dbo.Dim_Date d
        ON f.Inspection_Date_ID = d.Inspection_Date_ID
    INNER JOIN dbo.Dim_Result r
        ON f.Result_ID = r.Result_ID
    WHERE d.Inspection_Date IS NOT NULL
    GROUP BY YEAR(d.Inspection_Date)
) AS Yearly_Data
ORDER BY Yearly_Data.Inspection_Year;