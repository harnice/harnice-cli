# Worktrees

A worktree lets one project sit on its own git branch while every other project in the repository stays where it is.

Without worktrees, a repository has one folder and one checked-out branch. Switching branches for one harness switches every project in that folder at once. A worktree is another folder on your computer that is part of the same repository .git database, but is entirely independent from the main folder tree you usually interact with. It is checked out on a different branch, holding only the projects you move into it.

## Main folder and worktrees

**Main folder** is your repository folder itself, on whatever branch it has checked out. It never means the `main` branch.

**A branch worktree** holds only the projects you moved onto that branch. There is one per branch, and projects on the same branch share it. Harnice keeps worktrees in its app-data folder, out of your repository and out of any synced folder:

- macOS: `~/Library/Application Support/Harnice/worktrees/<repository>/<branch>/`
- Windows: `%APPDATA%\Harnice\worktrees\<repository>\<branch>\`

## When to use one

Use a worktree when you want to change one project on a branch while it keeps **referencing other projects on other branches**. A harness's source system and library parts are always read from the main folder, so a harness in a worktree builds against whatever branch the main folder has checked out.

If a build needs a referenced project's branch, check that branch out in the main folder instead: delete its worktree and choose **Yes, and check out the branch in the main folder** (below). When a build reads a system that is also checked out in a worktree, the build log says so:

```
harnice: S100 rev1 is also in worktree fix-connectors; this build used the main folder's copy (branch main). Delete the fix-connectors worktree and check out fix-connectors in the main folder to build against it.
```

## Opening or starting a project on another branch

Right-click **Open project…** or **New project…** in the Projects panel. Each item opens a list of repositories and their branches, newest first.

- **Open project already existing on another branch into a worktree** makes a worktree for the branch you pick, then opens the folder picker there. The main folder stays on its branch. First it asks for one folder to check out; leave it blank for the whole repository. Cancel the picker and the new worktree is removed. A branch that already has a worktree is used as it is.
- **Open project already existing on another branch into the main folder** checks the branch out in the main folder, then opens the folder picker there. Every other project in the main folder moves to that branch too. Cancel the picker and the main folder goes back to the branch it had. If uncommitted changes are in the way, git refuses and nothing changes. A branch that already has a worktree can be opened from that worktree instead.
- **New project on an existing branch into a worktree** does the same as the first item, with the New project form in place of the folder picker.

The worktree items also have **+ New branch from here**, which makes a branch from the main folder's branch.

### A harness for a position in a system

Right-click the harness buttons in a system's block diagram for the same branch list:

- **Design a new harness on a branch in the main worktree** checks the branch out in the main folder, then opens the New project form there.
- **Design a new harness on a branch in a worktree** creates the harness in the branch's worktree. The harness joins the project list, open from the worktree, and **Open design…** opens that copy.
- **Load an existing design from a branch in the main worktree** checks the branch out in the main folder, then opens the folder picker there. Designs cannot be loaded from a worktree.

The system stays open and the position gets the harness's part number. When the system is in the main folder that switches, it shows that branch's copy; a branch that does not have the system is refused. Cancel the form or the picker and the main folder goes back to the branch it had. A system build reads harnesses from the main folder, so leave **Design exists** off for a harness in a worktree until it is on the main folder's branch.

The folder picker for **Open project…** and **New project…** starts in the library root of the last project you selected, in the main folder. After a **…into a worktree** item, it starts in that worktree's root folder instead.

## Deleting a worktree

**Delete worktree** first checks for uncommitted changes. If there are any, it lists them and offers **Commit…**, which opens the commit box for this project. Nothing is deleted.

Otherwise it asks:

| Answer | What happens |
| --- | --- |
| No | Nothing. |
| Yes, and close this project | Deletes the worktree folder and leaves no project open. Offered when the project is open from the worktree. The branch is kept. The project stays in the project list if the main folder has it; otherwise it leaves the list. |
| Yes, and keep this project open | Deletes the worktree folder. Offered when the project is open from the main folder, where it stays open. The branch is kept, with all its commits, so you can check it out again later. |
| Yes, and check out the branch in the main folder | Deletes the worktree and checks its branch out in the main folder, so its projects carry on there on the same branch. Every other project in the main folder moves to that branch too. Nothing needs to be pushed. |

## What harnice will not do

Git checks a branch out in one place at a time, and harnice keeps your work safe, so some actions are refused. Each refusal prints git's own message in the command line, followed by a `harnice:` line saying what to do. When the refusal is about a branch already in use, a popup also offers the fix.

| You tried | What happens |
| --- | --- |
| Check out, in the main folder, a branch a worktree is using | Refused. A popup names the projects in that worktree and offers to delete that worktree and check the branch out here, or to move this project into it. |
| Move a project to the branch the main folder has | Refused. A popup offers **Switch to Main folder**, or to check out the repository's default branch (e.g. `main`) in the main folder and put this project in a worktree for its branch. The second needs the project committed; if the worktree cannot be made, the main folder goes back to the branch it had. Other projects in the main folder move to the default branch. |
| Move a project to a branch that does not have it | Refused. A worktree only gets what is committed. Commit the project first, then make a new branch, or pick a branch that has it. |
| Move a project out of a worktree with uncommitted changes | Refused, listing the files. Commit or stash first. |
| Delete a worktree with uncommitted changes | Refused, listing the files, with an offer to commit. |
| Check a branch out in the main folder while the main folder has changes it would overwrite | Git refuses, and the worktree is left exactly as it was. |

A worktree folder deleted outside harnice is forgotten the next time the panel loads, and its projects fall back to the main folder.
