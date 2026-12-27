// fact_hour
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/energy/",
    ThisYear = Date.Year(DateTime.LocalNow()),
    Read = (kind, year) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = Folder & kind & "_" & Text.From(year) & ".csv"]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    // The file of a new year appears on its first day, so only that file may be missing
    ReadAll = (kind, first) => Table.Combine(List.RemoveNulls(List.Transform({first .. ThisYear + 1}, (y) => if y < ThisYear then Read(kind, y) else try Read(kind, y) otherwise null))),
    PriceRows = Table.TransformColumnTypes(ReadAll("price", 2019), {{"date", type date}, {"hour", Int64.Type}, {"price_eur_mwh", type number}, {"interval_hours", type number}}, "en-US"),
    PriceKey = Table.AddColumn(PriceRows, "hour_utc", each Text.Start([timestamp_utc], 13), type text),
    Weighted = Table.AddColumn(PriceKey, "weighted", each [price_eur_mwh] * [interval_hours], type number),
    // Hourly average, weighted by the length of each price: 1 hour until September 2025, 15 minutes since then
    Hourly = Table.Group(Weighted, {"hour_utc", "date", "hour"}, {{"w", each List.Sum([weighted]), type number}, {"n", each List.Sum([interval_hours]), type number}}, GroupKind.Local),
    Price = Table.AddColumn(Hourly, "price", each [w] / [n] / 1000, type number),
    ProductionRows = Table.TransformColumnTypes(ReadAll("production", 2025), {{"wind_sea", type number}, {"wind_land", type number}, {"sun", type number}, {"demand", type number}}, "en-US"),
    ProductionKey = Table.AddColumn(ProductionRows, "key", each Text.Start([timestamp_utc], 13), type text),
    Joined = Table.NestedJoin(Price, {"hour_utc"}, ProductionKey, {"key"}, "p", JoinKind.LeftOuter),
    Expanded = Table.ExpandTableColumn(Joined, "p", {"wind_sea", "wind_land", "sun", "demand"}),
    Share = Table.AddColumn(Expanded, "wind_sun_share", each ([wind_sea] + [wind_land] + [sun]) / [demand], type number),
    Band = Table.AddColumn(Share, "wind_sun_band", each if [wind_sun_share] = null then null else if [wind_sun_share] >= 0.75 then 1 else if [wind_sun_share] >= 0.5 then 2 else if [wind_sun_share] >= 0.25 then 3 else 4, Int64.Type),
    Result = Table.SelectColumns(Band, {"hour_utc", "date", "hour", "price", "demand", "wind_sun_share", "wind_sun_band"})
in
    Result

// fact_production
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/energy/",
    ThisYear = Date.Year(DateTime.LocalNow()),
    Read = (year) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = Folder & "production_" & Text.From(year) & ".csv"]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    Rows = Table.Combine(List.RemoveNulls(List.Transform({2025 .. ThisYear}, (y) => if y < ThisYear then Read(y) else try Read(y) otherwise null))),
    Key = Table.AddColumn(Rows, "hour_utc", each Text.Start([timestamp_utc], 13), type text),
    NoDemand = Table.RemoveColumns(Key, {"timestamp_utc", "date", "hour", "demand"}),
    // One row per hour and source, instead of one column per source
    Unpivoted = Table.UnpivotOtherColumns(NoDemand, {"hour_utc"}, "source_key", "mwh"),
    Filled = Table.SelectRows(Unpivoted, each [mwh] <> null and [mwh] <> ""),
    Typed = Table.TransformColumnTypes(Filled, {{"source_key", type text}, {"mwh", type number}}, "en-US")
in
    Typed

// dim_date
let
    First = #date(2019, 1, 1),
    Last = List.Max(fact_hour[date]),
    Days = Table.FromColumns({List.Dates(First, Duration.Days(Last - First) + 1, #duration(1, 0, 0, 0))}, type table [date = date]),
    Year = Table.AddColumn(Days, "year", each Date.Year([date]), Int64.Type),
    MonthNo = Table.AddColumn(Year, "month_no", each Date.Month([date]), Int64.Type),
    Month = Table.AddColumn(MonthNo, "month", each Date.ToText([date], "MMM", "en-US"), type text),
    Days2 = Table.AddColumn(Month, "days", each if Date.DayOfWeek([date], Day.Monday) >= 5 then "Saturday and Sunday" else "Monday to Friday", type text)
in
    Days2

// dim_hour
let
    Hours = Table.FromColumns({{0 .. 23}}, type table [hour = Int64.Type]),
    Label = Table.AddColumn(Hours, "label", each Text.From([hour]) & ":00", type text)
in
    Label

// dim_source
#table(type table [source_key = text, source = text, source_order = Int64.Type],
    {{"nuclear", "Nuclear", 1}, {"coal", "Coal", 2}, {"gas", "Gas", 3}, {"other", "Other", 4}, {"waste", "Other", 4}, {"biomass", "Other", 4}, {"wind_sea", "Wind at sea", 5}, {"wind_land", "Wind on land", 6}, {"sun", "Sun", 7}})

// updated
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/energy/updated.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"updated_dutch_time", type datetime}, {"data_until", type date}}, "en-US"),
    Result = Table.SelectColumns(Typed, {"table", "updated_dutch_time", "data_until"})
in
    Result
