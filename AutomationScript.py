import os
import sys
import hashlib
import subprocess
import smtplib
from email.message import EmailMessage
import schedule
import time

def DirectorySearch(Directory, RepoName):

    ScriptDirectory = os.path.dirname(os.path.abspath(__file__))

    CredFilePath = os.path.join(ScriptDirectory, "git_creds.txt")

    Username, Token = GetCredentials(CredFilePath)

    if Username is None or Token is None:
        print("Cannot proceed without valid credentials.")
        return
    else:
        print(f"[AUTH] Credentials loaded for user: {Username}")

    Stats = {
        "folders": 0,
        "new": 0,
        "modified": 0,
        "unchanged": 0,
        "pushed": 0,
        "already_tracked": 0,
        "failed": 0
    }

    if(os.path.exists(Directory)):

        LogDirectory = os.path.join(ScriptDirectory, "AutomationLogs")

        if not os.path.isdir(LogDirectory):
            os.makedirs(LogDirectory)
        else:
            print("Directory exists")


        for Foldername,SubFolder,FileName in os.walk(Directory):

            SubFolder[:] = [
                    folder for folder in SubFolder
                    if folder != "AutomationLogs"
                ]

            Category = os.path.basename(Foldername)

            if Category not in("Practice", "Competitive"):
                continue

            Stats["folders"] += 1

            Folder = os.path.basename(os.path.dirname(Foldername))

            LanguageLogDirectory = os.path.join(LogDirectory,Folder)

            os.makedirs(LanguageLogDirectory, exist_ok=True)


            LogFilePath = os.path.join(LanguageLogDirectory,Category + ".txt")

            if not os.path.exists(LogFilePath):
                fobj = open(LogFilePath, "w")
                
                print(f"[LOG] Created new log file : {LogFilePath}")

                fobj.close()
            else:
                print(f"[LOG] Using existing log   : {LogFilePath}")

            print("\n" + "-"*80)
            print(f"[FOLDER] {Foldername}")
            print("-"*80)

            Files = read_log(LogFilePath)

            candidates = []

            for Fname in FileName:

                FilePath = os.path.join(Foldername,Fname)

                if (os.path.getsize(FilePath) == 0):
                    print("Empty: ", FilePath)

                else:
                    CheckSum = CalculateCheckSum(FilePath)

                    if Fname not in Files:
                        status = "NEW"

                        Stats["new"] += 1

                        candidates.append({
                            "name": Fname,
                            "path": FilePath,
                            "CheckSum": CheckSum,
                            "status": status
                        })

                    elif CheckSum != Files[Fname]:
                        status = "MODIFIED"

                        Stats["modified"] += 1


                        candidates.append({
                            "name": Fname,
                            "path": FilePath,
                            "CheckSum": CheckSum,
                            "status": status
                        })

                    else:
                        Stats["unchanged"] += 1

            candidates.sort(
                key=lambda x: 0 if x["status"] == "MODIFIED" else 1
            )

            candidates = candidates[:5]

            if candidates:
                print(f"\n  → {len(candidates)} file(s) selected for upload:")
                for c in candidates:
                    print(f"      • {c['name']}  [{c['status']}]")
            else:
                print("\n  → No files selected for upload.")

            process_candidates(Directory, LogFilePath, candidates, Category, Username, Token, RepoName, Stats)


    else :
        print("Directory Does not exist")

    return Stats



def CalculateCheckSum(FilePath):
    fobj = open(FilePath, "rb")

    hobj = hashlib.md5()

    Buffer = fobj.read(4096)

    while(len(Buffer) > 0):
        hobj.update(Buffer)
        Buffer = fobj.read(4096)

    fobj.close()

    return hobj.hexdigest()

def read_log(LogFilePath):
    Uploaded_Files = {}

    if not os.path.exists(LogFilePath):
        return Uploaded_Files

    fobj = open(LogFilePath, "r")

    for Line in fobj:
        Line = Line.strip()

        if not Line:
            continue

        if "|" not in Line:
            print("SKIPPING MALFORMED LOG LINE:", Line)
            continue

        FileName, CheckSum = Line.split("|", 1)

        Uploaded_Files[FileName] = CheckSum

    fobj.close()

    return Uploaded_Files

def update_log(LogFilePath, FileName, NewChecksum):

    uploaded_files = read_log(LogFilePath)

    uploaded_files[FileName] = NewChecksum

    fobj = open(LogFilePath, "w")

    for FileName, Checksum in uploaded_files.items():

        fobj.write(FileName + "|" + Checksum + "\n")

    fobj.close()

def GitAdd(Directory, candidates):

    for candidate in candidates:

        GitFilePath = os.path.relpath(
            candidate["path"],
            Directory
        )

        result = subprocess.run(
            ["git", "add", GitFilePath],
            cwd=Directory,
            capture_output=True,
            text=True,
            timeout=60
        )

        print("[GIT ADD] ", GitFilePath)

        if result.returncode == 0:

            print("OK")
        else:
            print("FAILED")
            return False

    return True

def GitCommit(Directory, Category):

    CommitMessage = "Daily upload: " + Category

    result = subprocess.run(
        ["git", "commit", "-m", CommitMessage],
        cwd=Directory,
        capture_output=True,
        text=True,
        timeout=60
    )

    print("[GIT COMMIT] ", CommitMessage)

    if result.returncode == 0:

        print("OK")
    else:
        print("FAILED")

    return result.returncode == 0

def GitPush(Directory, Username, Token, RepoName):

    RemoteUrl = "https://" + Username + ":" + Token + "@github.com/" + Username + "/" + RepoName + ".git"

    result = subprocess.run(
        ["git", "push", RemoteUrl, "main"],
        cwd=Directory,
        capture_output=True,
        text=True,
        timeout=120
    )

    SafeStdout = result.stdout.replace(Token, "***")
    SafeStderr = result.stderr.replace(Token, "***")

    print("[GIT PUSH]   origin/main ... ")

    if result.returncode == 0:
        print("OK")
    else:
        print("FAILED")
        print("Reason",result.stderr)

    return result.returncode == 0

def GitTracked(Directory, FilePath):

    GitFilePath = os.path.relpath(FilePath, Directory)

    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", GitFilePath],
        cwd=Directory,
        capture_output=True,
        text=True,
        timeout=60
    )

    return result.returncode == 0

def GitUnchanged(Directory, FilePath):

    GitFilePath = os.path.relpath(FilePath, Directory)

    result = subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", GitFilePath],
        cwd=Directory,
        capture_output=True,
        text=True,
        timeout=60
    )

    
    return result.returncode == 0

def process_candidates(Directory, LogFilePath, candidates, Category, Username, Token, RepoName, Stats):

    if not candidates:
        print("\nNo files to upload.")
        return

    print("\nFiles selected for upload:")

    FilesToUpload = []
    FilesAlreadyTracked = []

    for candidate in candidates:

        print(
            candidate["status"],
            candidate["name"]
        )

        if GitTracked(Directory, candidate["path"]) and GitUnchanged(Directory, candidate["path"]):

            FilesAlreadyTracked.append(candidate)

            Stats["already_tracked"] += 1

        else:

            FilesToUpload.append(candidate)

    if FilesAlreadyTracked:
        print(f"\n  [SKIP] {len(FilesAlreadyTracked)} file(s) already committed and unchanged:")
        for c in FilesAlreadyTracked:
            print(f"      • {c['name']}")

    for candidate in FilesAlreadyTracked:

        update_log(
            LogFilePath,
            candidate["name"],
            candidate["CheckSum"]
        )

    if not FilesToUpload:
        print("\n Nothing new to push. Log synced.")
        return
    else:
        print(f"\n {len(FilesToUpload)} files queued for upload.")

    print("Files going to git add: ")
    for candidate in FilesToUpload:
        print(candidate["name"])

    #############################################################
    ##
    ##  git add
    ##
    #############################################################

    if not GitAdd(Directory, FilesToUpload):

        print("Git add failed.")
        Stats["failed"] += 1
        return

    #############################################################
    ##
    ##  git commit
    ##
    #############################################################
    if not GitCommit(Directory, Category):

        print("Git commit failed.")
        Stats["failed"] += 1
        return

    #############################################################
    ##
    ##  git push
    ##
    #############################################################

    if not GitPush(Directory, Username, Token, RepoName):

        print("Git push failed.")
        Stats["failed"] += 1
        return

    for candidate in FilesToUpload:

        update_log(
            LogFilePath,
            candidate["name"],
            candidate["CheckSum"]
        )
        Stats["pushed"] += 1

def GetCredentials(CredFilePath):

    if not os.path.exists(CredFilePath):
        print("Credential file not found:", CredFilePath)
        return None, None

    fobj = open(CredFilePath, "r")
    Lines = fobj.readlines()

    if len(Lines) < 2:
        print("Credential file is malformed. Expected username and token on separate lines.")
        return None, None

    Username = Lines[0].strip()
    Token = Lines[1].strip()

    if not Username or not Token:
        print("Credential file has empty username or token.")
        return None, None

    fobj.close()

    return Username, Token

def SummaryReport(Stats):

    if Stats is not None:
        print("\n" + "="*80)
        print(" EXECUTION SUMMARY ".center(80, "="))
        print("="*80)
        print(f"  Folders scanned      : {Stats['folders']}")
        print(f"  New files found      : {Stats['new']}")
        print(f"  Modified files       : {Stats['modified']}")
        print(f"  Unchanged files      : {Stats['unchanged']}")
        print(f"  Already tracked      : {Stats['already_tracked']}")
        print(f"  Files pushed         : {Stats['pushed']}")
        print(f"  Failures             : {Stats['failed']}")
        print("="*80)

def sendMail():

    sender_email = "lovedamonsalvatore362@gmail.com"

    app_password = "vmsv revc yibw mbtx"

    receiver_email = "kundalwalyash@gmail.com"

    subject = "Github Repository Updated"

    body = '''
        Files are uploaded to the Programming Repository

        At Github account with username yashkundalwal

        Thank You!!
    '''

    msg = EmailMessage()

    msg["From"] = sender_email
    msg["To"] = receiver_email
    msg["Subject"] = subject

    msg.set_content(body)

    smtp = smtplib.SMTP_SSL("smtp.gmail.com",465)

    smtp.login(sender_email,app_password)

    smtp.send_message(msg)

    smtp.quit()


def main():

    Border = "-"*80
    print(Border)
    print("MARVELLOUS AUTOMATION SCRIPT")
    print(Border)
    if(len(sys.argv) == 2):

        if(sys.argv[1] == "--h" or sys.argv[1] == "--H"):
            print("This Automation script is used to Push the programs in the  Directory to GitHub")
            print("For better usage please check --u flag")

        elif(sys.argv[1] == "--u" or sys.argv[1] == "--U"):
            print("Please execute the script as:")
            print("python FileName.py DirectoryName")
            print("Directory Name should be Absolute Path")
            print("--------------------------------------------")
            print("Please make a repository of the given Directory")
            print("using commands like")
            print("git init")
            print("git branch -M main")
            print("git remote add origin /link to the github repository where the work should be presented/")

        elif(sys.argv[1] == "--d" or sys.argv[1] == "--D"):
            print("This Automation Script pushes 5 file from each folder,subfolder from the given Directory")

        else:
            DirectoryName = sys.argv[1]
            RepoName = "Programming"

            Stats = DirectorySearch(DirectoryName, RepoName)

            SummaryReport(Stats)

            sendMail()
            

    else:
        print("Invalid Number of Arguments")
        print("Please use --h or --u or --d for more information")

    print(Border)
    print("THANK YOU FOR USING MARVELLOUS AUTOMATION SCRIPT")
    print(Border)



if __name__ == "__main__":
    main()