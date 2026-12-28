// period
let
    Base = "https://raw.githubusercontent.com",
    Read = (path) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/" & path]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    Updated = Table.TransformColumnTypes(Read("data/trains/updated.csv"), {{"data_until", type date}}, "en-US"),
    LastDay = List.Max(Updated[data_until]),
    Starts = Table.Sort(Table.TransformColumnTypes(Read("config/timetables.csv"), {{"start_date", type date}, {"timetable", type text}}, "en-US"), {{"start_date", Order.Ascending}}),
    Now = Table.Last(Table.SelectRows(Starts, each [start_date] <= LastDay)),
    // Weekdays with data since the last timetable change. 25 weekdays = 5 weeks
    Days = Table.Combine(List.Transform(Table.SelectRows(Read("data/trains/files.csv"), each [kind] = "days")[file], each Table.SelectColumns(Read("data/trains/" & _), {"date"}))),
    Dates = Table.TransformColumnTypes(Days, {{"date", type date}}, "en-US")[date],
    FirstFile = #date(2026, 9, 1),
    Since = List.Max({Now[start_date], FirstFile}),
    Weekdays = List.Count(List.Select(List.Distinct(Dates), each _ >= Since and Date.DayOfWeek(_, Day.Monday) < 5)),
    Enough = Weekdays >= 25,
    Used = if Enough then Now else Table.Last(Table.SelectRows(Starts, each [start_date] < Now[start_date])),
    Last = if Enough then LastDay else Date.AddDays(Now[start_date], -1),
    First = List.Max({Used[start_date], Date.AddDays(Last, -90), FirstFile}),
    Newer = Table.SelectRows(Starts, each [start_date] > Used[start_date] and [start_date] <= Date.From(DateTime.LocalNow())),
    Result = #table(type table [first_day = date, last_day_counted = date, last_day = date, timetable = text, new_timetable = date],
        {{First, Last, LastDay, Used[timetable], if Table.IsEmpty(Newer) then null else Newer{0}[start_date]}})
in
    Result

// fact_trip
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/trains/",
    Headers = (binary) => Table.PromoteHeaders(Csv.Document(binary, [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    P = period{0},
    Files = Table.TransformColumnTypes(Headers(Web.Contents(Base, [RelativePath = Folder & "files.csv"])), {{"first", type date}, {"last", type date}}, "en-US"),
    Needed = Table.SelectRows(Files, each [kind] = "trips" and (([last] >= P[first_day] and [first] <= P[last_day_counted]) or [last] = P[last_day])),
    Types = Table.TransformColumnTypes(Headers(Web.Contents(Base, [RelativePath = Folder & "types.csv"])), {{"type_no", Int64.Type}}, "en-US"),
    International = List.Buffer(Table.SelectRows(Types, each not List.Contains({"Intercity", "Intercity direct", "Sprinter", "Nachttrein"}, [type]))[type_no]),
    Rows = Table.Combine(List.Transform(Needed[file], each Headers(Binary.Decompress(Web.Contents(Base, [RelativePath = Folder & _]), Compression.GZip)))),
    Typed = Table.TransformColumnTypes(Rows, {{"date", type date}, {"route", Int64.Type}, {"minute", Int64.Type}, {"type_no", Int64.Type}, {"delay", Int64.Type}, {"cancelled", Int64.Type}}, "en-US"),
    Kept = Table.SelectRows(Typed, each ([date] >= P[first_day] and [date] <= P[last_day_counted]) or [date] = P[last_day]),
    // One number for the departure: the minute of the day, and 1 more for an international train
    Departure = Table.AddColumn(Kept, "dep", each [minute] * 2 + (if List.Contains(International, [type_no]) then 1 else 0), Int64.Type),
    Outcome = Table.AddColumn(Departure, "result_no", each if [cancelled] = 1 then 5 else if [delay] < 3 then 1 else if [delay] < 5 then 2 else if [delay] < 15 then 3 else 4, Int64.Type),
    Result = Table.SelectColumns(Outcome, {"date", "route", "dep", "type_no", "delay", "result_no"})
in
    Result

// dim_route
let
    Base = "https://raw.githubusercontent.com",
    Read = (path) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/" & path]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    Stations = Read("config/train_stations.csv"),
    Routes = Table.TransformColumnTypes(Read("data/trains/routes.csv"), {{"route", Int64.Type}}, "en-US"),
    From = Table.ExpandTableColumn(Table.NestedJoin(Routes, {"from_code"}, Stations, {"code"}, "f"), "f", {"station"}, {"from_station"}),
    To = Table.ExpandTableColumn(Table.NestedJoin(From, {"to_code"}, Stations, {"code"}, "t"), "t", {"station"}, {"to_station"}),
    Result = Table.TransformColumnTypes(Table.SelectColumns(To, {"route", "from_station", "to_station"}), {{"from_station", type text}, {"to_station", type text}})
in
    Result

// dim_date
let
    P = period{0},
    First = List.Min({P[first_day], Date.AddDays(P[last_day], -29)}),
    Days = Table.FromColumns({List.Dates(First, Duration.Days(P[last_day] - First) + 1, #duration(1, 0, 0, 0))}, type table [date = date]),
    Number = Table.AddColumn(Days, "day_no", each Date.DayOfWeek([date], Day.Monday) + 1, Int64.Type),
    Name = Table.AddColumn(Number, "day", each Date.DayOfWeekName([date], "en-US"), type text),
    Group = Table.AddColumn(Name, "days", each if [day_no] >= 6 then "Sat–Sun" else "Mon–Fri", type text),
    Week = Table.AddColumn(Group, "week_start", each Date.StartOfWeek([date], Day.Monday), type date),
    InPeriod = Table.AddColumn(Week, "in_period", each if [date] >= P[first_day] and [date] <= P[last_day_counted] then 1 else 0, Int64.Type)
in
    InPeriod

// dim_time
let
    Numbers = Table.FromColumns({{0 .. 2879}}, type table [dep = Int64.Type]),
    Minute = Table.AddColumn(Numbers, "minute", each Number.IntegerDivide([dep], 2), Int64.Type),
    Hour = Table.AddColumn(Minute, "hour", each Number.IntegerDivide([minute], 60), Int64.Type),
    Clock = Table.AddColumn(Hour, "clock", each [minute] / 60, type number),
    Label = Table.AddColumn(Clock, "leaves_at", each Text.From([hour]) & ":" & Text.PadStart(Text.From(Number.Mod([minute], 60)), 2, "0") & (if Number.Mod([dep], 2) = 1 then "*" else ""), type text)
in
    Label

// dim_type
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/trains/types.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"type_no", Int64.Type}, {"type", type text}}, "en-US")
in
    Typed

// fact_day
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/trains/",
    Read = (file) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = Folder & file]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    First = List.Min(dim_date[date]),
    Files = Table.TransformColumnTypes(Read("files.csv"), {{"last", type date}}, "en-US"),
    Rows = Table.Combine(List.Transform(Table.SelectRows(Files, each [kind] = "days" and [last] >= First)[file], Read)),
    Typed = Table.TransformColumnTypes(Rows, {{"date", type date}, {"arrivals", Int64.Type}, {"cancelled", Int64.Type}, {"late3", Int64.Type}, {"late5", Int64.Type}, {"late15", Int64.Type}}, "en-US"),
    Kept = Table.SelectRows(Typed, each [date] >= First)
in
    Kept

// updated
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/trains/updated.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"updated_dutch_time", type datetime}, {"data_until", type date}}, "en-US"),
    Result = Table.SelectColumns(Typed, {"table", "updated_dutch_time", "data_until"})
in
    Result
