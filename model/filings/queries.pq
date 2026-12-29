// updated
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/filings/updated.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"updated_dutch_time", type datetime}, {"first_day", type date}, {"last_day", type date}}, "en-US"),
    Result = Table.SelectColumns(Typed, {"table", "updated_dutch_time", "first_day", "last_day"})
in
    Result

// dim_company
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/filings/companies.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"cik", Int64.Type}, {"company", type text}, {"exchange", type text}, {"industry", type text}}, "en-US")
in
    Typed

// dim_problem
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/config/problems.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"problem_no", Int64.Type}, {"problem", type text}, {"short", type text}, {"news", type text}, {"phrase", type text}}, "en-US")
in
    Typed

// dim_date
let
    First = updated{0}[first_day],
    Days = Table.FromColumns({List.Dates(First, Duration.Days(updated{0}[last_day] - First) + 1, #duration(1, 0, 0, 0))}, type table [date = date]),
    Month = Table.AddColumn(Days, "month", each Date.StartOfMonth([date]), type date)
in
    Month

// fact_report
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/filings/",
    Read = (file) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = Folder & file]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    // One file per month
    Rows = Table.Combine(List.Transform(Table.SelectRows(Read("files.csv"), each [kind] = "reports")[file], Read)),
    // The address of the official report at the SEC
    Link = Table.AddColumn(Rows, "url", each "https://www.sec.gov/Archives/edgar/data/" & [cik] & "/" & Text.Remove([report], "-") & "/" & [file], type text),
    Typed = Table.TransformColumnTypes(Link, {{"date", type date}, {"cik", Int64.Type}, {"news", type text}, {"problem", Int64.Type}}, "en-US"),
    Result = Table.SelectColumns(Typed, {"date", "cik", "news", "problem", "url"})
in
    Result

// fact_problem
let
    Base = "https://raw.githubusercontent.com",
    Folder = "rodrigosjournal/powerbi-portfolio-data/main/data/filings/",
    Read = (file) => Table.PromoteHeaders(Csv.Document(Web.Contents(Base, [RelativePath = Folder & file]), [Delimiter = ",", Encoding = 65001]), [PromoteAllScalars = true]),
    // One row per report and kind of problem
    Rows = Table.Combine(List.Transform(Table.SelectRows(Read("files.csv"), each [kind] = "problems")[file], Read)),
    Typed = Table.TransformColumnTypes(Rows, {{"date", type date}, {"cik", Int64.Type}, {"problem_no", Int64.Type}}, "en-US"),
    Result = Table.SelectColumns(Typed, {"date", "cik", "problem_no"})
in
    Result
